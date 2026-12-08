"""GET every object from the formal MinIO package and compare its SHA-256."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
if __package__:
    from .verify_published_dataset import https_endpoint
else:
    from verify_published_dataset import https_endpoint


def digest_stream(response) -> str:
    digest = hashlib.sha256()
    try:
        for chunk in response.stream(1024 * 1024, decode_content=False):
            digest.update(chunk)
    finally:
        response.close()
        response.release_conn()
    return digest.hexdigest()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=Path("data/review/dateloop_v0_formal_20261121"))
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--endpoint", default=os.environ.get("MINIO_ENDPOINT"))
    parser.add_argument("--bucket", default=os.environ.get("MINIO_BUCKET"))
    parser.add_argument("--prefix", default=os.environ.get("MINIO_PREFIX"))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    try:
        host = https_endpoint(args.endpoint, os.environ.get("MINIO_SECURE"))
    except ValueError as exc:
        parser.error(str(exc))
    inventory = json.loads((args.inventory or args.package / "upload_inventory.json").read_text(encoding="utf-8"))
    if not isinstance(inventory.get("files"), list) or not inventory["files"]:
        parser.error("formal verification inventory must contain at least one file")
    bucket = args.bucket or inventory["object_prefix"].split("//", 1)[-1].split("/", 1)[0]
    prefix = args.prefix or inventory["object_prefix"].split("/", 3)[-1].rstrip("/")
    access = os.environ.get("MINIO_ACCESS_KEY") or os.environ.get("AWS_ACCESS_KEY_ID")
    secret = os.environ.get("MINIO_SECRET_KEY") or os.environ.get("AWS_SECRET_ACCESS_KEY")
    if not access or not secret:
        raise SystemExit("set MINIO_ACCESS_KEY and MINIO_SECRET_KEY")
    from minio import Minio

    client = Minio(host, access_key=access, secret_key=secret, secure=True, region="us-east-1")
    errors = []
    verified = 0
    for item in inventory["files"]:
        name = item.get("object_path", item["path"])
        try:
            observed = digest_stream(client.get_object(bucket, f"{prefix}/{name}"))
            if observed != item["sha256"]:
                errors.append({"path": name, "reason": "sha256_mismatch", "expected": item["sha256"], "observed": observed})
            else:
                verified += 1
        except Exception as exc:  # noqa: BLE001
            errors.append({"path": name, "reason": f"get_failed:{type(exc).__name__}"})
    report = {"schema_version": "formal-minio-get-verification.v1", "status": "pass" if not errors else "failed", "bucket": bucket, "prefix": prefix, "expected": len(inventory["files"]), "verified": verified, "errors": errors}
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
