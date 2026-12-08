"""Upload the frozen package through MinIO put_object with bounded concurrency.

Credentials and endpoint are supplied through environment variables.  The
script intentionally sends no custom metadata headers.  It verifies every
local file before upload and records an idempotent receipt.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import sys
from pathlib import Path


# Label Studio's vendored packages contain a cffi Python module that can be
# paired with a different native extension than the user's MinIO environment.
# The uploader needs the user's MinIO dependencies and does not need the
# Label Studio package directory.
_label_studio_packages = (Path(__file__).resolve().parents[1] / "data" / "label_studio" / "python_packages").resolve()
sys.path[:] = [entry for entry in sys.path if Path(entry or ".").resolve() != _label_studio_packages]

if __package__:
    from .verify_published_dataset import https_endpoint
else:
    from verify_published_dataset import https_endpoint


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def endpoint_parts(value: str) -> tuple[str, bool]:
    return https_endpoint(value, os.environ.get("MINIO_SECURE")), True


def client_from_env(endpoint: str, secure: bool):
    if secure is not True:
        raise ValueError("formal upload requires HTTPS")
    from minio import Minio

    access_key = os.environ.get("MINIO_ACCESS_KEY") or os.environ.get("AWS_ACCESS_KEY_ID")
    secret_key = os.environ.get("MINIO_SECRET_KEY") or os.environ.get("AWS_SECRET_ACCESS_KEY")
    if not access_key or not secret_key:
        raise RuntimeError("set MINIO_ACCESS_KEY and MINIO_SECRET_KEY in the process environment")
    return Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=secure, region="us-east-1")


def write_receipt(path: Path, receipt: dict) -> None:
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def upload_one(package: Path, bucket: str, prefix: str, item: dict, endpoint: str, secure: bool, part_size: int) -> dict:
    relative = Path(item["path"])
    local = package / relative
    if not local.is_file():
        raise FileNotFoundError(local)
    expected_size = int(item["bytes"])
    if local.stat().st_size != expected_size:
        raise ValueError(f"size mismatch before upload: {relative}")
    actual_sha = sha256_file(local)
    if actual_sha != item["sha256"]:
        raise ValueError(f"sha256 mismatch before upload: {relative}")
    object_relative = item.get("object_path", relative.as_posix())
    object_name = f"{prefix.rstrip('/')}/{object_relative}"
    client = client_from_env(endpoint, secure)
    with local.open("rb") as stream:
        # Do not pass metadata or custom headers.  A single internal part
        # worker avoids the unsigned-header path observed with upload_file.
        client.put_object(
            bucket,
            object_name,
            stream,
            length=expected_size,
            part_size=part_size,
            num_parallel_uploads=1,
        )
    stat = client.stat_object(bucket, object_name)
    if stat.size != expected_size:
        raise ValueError(f"remote size mismatch: {relative}")
    return {
        "path": relative.as_posix(),
        "object_path": object_relative,
        "object": object_name,
        "bytes": expected_size,
        "sha256": actual_sha,
        "remote_size": stat.size,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=Path("data/review/dateloop_v0_formal_20261121"))
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--endpoint", default=os.environ.get("MINIO_ENDPOINT"), help="HTTPS URL or host:port")
    parser.add_argument("--bucket", default=os.environ.get("MINIO_BUCKET"))
    parser.add_argument("--prefix", default=os.environ.get("MINIO_PREFIX"))
    parser.add_argument("--max-workers", type=int, default=2)
    parser.add_argument("--part-size-mib", type=int, default=10)
    parser.add_argument("--smoke-count", type=int, default=0, help="explicit partial smoke: first N inventory rows; default 0 uploads all")
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args(argv)
    if not args.endpoint or not args.bucket:
        raise SystemExit("provide --endpoint/--bucket or MINIO_ENDPOINT/MINIO_BUCKET")
    if args.smoke_count < 0:
        parser.error("--smoke-count must be zero (all) or a positive smoke limit")
    try:
        endpoint, secure = endpoint_parts(args.endpoint)
    except ValueError as exc:
        parser.error(str(exc))
    inventory_path = args.inventory or args.package / "upload_inventory.json"
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    prefix = args.prefix or inventory["object_prefix"].split("/", 3)[-1].rstrip("/")
    if not isinstance(inventory.get("files"), list) or not inventory["files"]:
        parser.error("formal upload inventory must contain at least one file")
    smoke_only = args.smoke_count > 0
    items = inventory["files"] if args.smoke_count == 0 else inventory["files"][: args.smoke_count]
    max_workers = max(1, min(args.max_workers, 2))
    part_size = max(5, args.part_size_mib) * 1024 * 1024
    receipt = {
        "schema_version": "formal-minio-upload.v3",
        "status": "running",
        "scope": "smoke_only" if smoke_only else "full_inventory",
        "smoke_only": smoke_only,
        "inventory_objects": len(inventory["files"]),
        "full_upload_completed": False,
        "dataset_id": inventory["dataset_id"],
        "bucket": args.bucket,
        "transport": "https",
        "object_prefix": f"{prefix}/",
        "method": "minio.put_object",
        "max_workers": max_workers,
        "part_size_bytes": part_size,
        "requested_objects": len(items),
        "uploaded_objects": [],
        "failures": [],
    }
    output = args.receipt or args.package / "minio_upload_receipt_20261121.json"
    receipt["uploaded_count"] = 0
    receipt["failed_count"] = 0
    write_receipt(output, receipt)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(upload_one, args.package, args.bucket, prefix, item, endpoint, secure, part_size) for item in items]
        for item, future in zip(items, futures):
            try:
                receipt["uploaded_objects"].append(future.result())
            except Exception as exc:  # noqa: BLE001 - preserve per-object failure receipt
                receipt["failures"].append({"path": item.get("path"), "error": repr(exc)})
            receipt["uploaded_count"] = len(receipt["uploaded_objects"])
            receipt["failed_count"] = len(receipt["failures"])
            write_receipt(output, receipt)
    if receipt["failures"]:
        receipt["status"] = "failed"
    elif smoke_only:
        receipt["status"] = "smoke_passed"
    else:
        receipt["status"] = "passed"
        receipt["full_upload_completed"] = True
    write_receipt(output, receipt)
    print(json.dumps({"status": receipt["status"], "uploaded": receipt["uploaded_count"], "failed": receipt["failed_count"], "receipt": str(output)}, ensure_ascii=False, indent=2))
    return 0 if not receipt["failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
