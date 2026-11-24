"""Read the uploaded DateLoop dataset and compare it to the reviewed build."""

import argparse
import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse


CHUNK_SIZE = 1024 * 1024
INVENTORY_NAME = "upload_inventory.json"
INVENTORY_SCHEMA = "dateloop-upload-inventory-v1"
SHA256_PATTERN = r"sha256:[0-9a-f]{64}"


def https_endpoint(value, secure_setting=None):
    """Validate an explicit remote endpoint without inspecting credentials.

    Bare host[:port] values retain their existing meaning, using HTTPS. S3
    bucket names and localhost are never supplied as endpoint defaults.
    Local inventory helpers do not need a remote endpoint.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError("provide --endpoint or MINIO_ENDPOINT for HTTPS object verification")
    value = value.strip()
    parsed = urlparse(value if "://" in value else "https://" + value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment or any(char.isspace() for char in value)):
        raise ValueError("MinIO endpoint must be an HTTPS host[:port], without credentials or a path")
    # Accessing port also rejects malformed or out-of-range values.
    parsed.port
    if secure_setting is not None and str(secure_setting).strip().lower() != "true":
        raise ValueError("formal object access requires TLS; MINIO_SECURE must be true or unset")
    return parsed.netloc


def sha256_chunks(chunks):
    digest = hashlib.sha256()
    for chunk in chunks:
        digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def sha256_file(path):
    with path.open("rb") as stream:
        return sha256_chunks(iter(lambda: stream.read(CHUNK_SIZE), b""))


def write_inventory(stage, dataset_version):
    publication = stage / "publication"
    objects = {"manifest.json": dataset_version["manifest_sha256"]}
    for root, directory in ((stage, "yolo"), (stage, "ocr"), (publication, "annotations")):
        for path in sorted((root / directory).rglob("*")):
            if path.is_file():
                objects[path.relative_to(root).as_posix()] = sha256_file(path)
    inventory = {
        "schema_version": INVENTORY_SCHEMA,
        "dataset_id": dataset_version["dataset_id"],
        "manifest_uri": dataset_version["manifest_uri"],
        "objects": objects,
    }
    with (publication / INVENTORY_NAME).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(inventory, stream, sort_keys=True, indent=2)
        stream.write("\n")


def read_inventory(path):
    raw = path.read_bytes()
    inventory = json.loads(raw)
    if not isinstance(inventory, dict) or inventory.get("schema_version") != INVENTORY_SCHEMA:
        raise ValueError("expected a DateLoop upload inventory")
    dataset_id = inventory["dataset_id"]
    uri = inventory["manifest_uri"]
    if not re.fullmatch(r"ds_[0-9A-HJKMNP-TV-Z]{26}", dataset_id):
        raise ValueError("invalid dataset_id in upload inventory")
    match = re.fullmatch(r"s3://([A-Za-z0-9][A-Za-z0-9._-]*)/([A-Za-z0-9_./-]+)/manifest\.json", uri)
    if not match:
        raise ValueError("invalid manifest URI in upload inventory")
    bucket, prefix = match.groups()
    segments = prefix.split("/")
    if segments[-1] != dataset_id or any(part in ("", ".", "..") for part in segments):
        raise ValueError("manifest URI does not match the dataset prefix")

    objects = inventory["objects"]
    required = {"manifest.json", "yolo/data.yaml", *(f"ocr/{split}.txt" for split in ("train", "val", "test"))}
    if not isinstance(objects, dict) or not required <= objects.keys():
        raise ValueError("upload inventory is missing required files")
    for name, digest in objects.items():
        valid_path = name == "manifest.json" or re.fullmatch(r"(?:yolo|ocr|annotations)/[A-Za-z0-9_./-]+", name)
        if (not valid_path or any(part in ("", ".", "..") for part in name.split("/"))
                or not isinstance(digest, str) or not re.fullmatch(SHA256_PATTERN, digest)):
            raise ValueError("invalid object path or digest in upload inventory")
    return inventory, bucket, prefix, sha256_chunks((raw,))


def verify_object_hashes(client, bucket, prefix, objects):
    checked = Counter()
    errors = []
    for name, expected in sorted(objects.items()):
        try:
            response = client.get_object(bucket, f"{prefix}/{name}")
            try:
                observed = sha256_chunks(response.stream(CHUNK_SIZE, decode_content=False))
            finally:
                response.close()
                response.release_conn()
        except Exception as exc:
            errors.append({"path": name, "reason": f"read_failed ({type(exc).__name__})"})
            continue
        if observed != expected:
            errors.append({"path": name, "reason": "sha256_mismatch"})
        else:
            checked[name.split("/", 1)[0]] += 1
    return checked, errors


def verify_inventory(client, path):
    inventory, bucket, prefix, inventory_sha256 = read_inventory(path)
    checked, errors = verify_object_hashes(client, bucket, prefix, inventory["objects"])
    return {
        "status": "failed" if errors else "pass",
        "dataset_id": inventory["dataset_id"],
        "inventory_sha256": inventory_sha256,
        "manifest_sha256": inventory["objects"]["manifest.json"],
        "objects_expected": len(inventory["objects"]),
        "objects_verified": sum(checked.values()),
        "verified_by_directory": dict(checked),
        "errors": errors,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--report", type=Path, help="Write the result to a new JSON file")
    parser.add_argument("--endpoint", default=os.environ.get("MINIO_ENDPOINT"), help="HTTPS URL or host[:port]; required for remote verification")
    args = parser.parse_args(argv)

    try:
        endpoint = https_endpoint(args.endpoint, os.environ.get("MINIO_SECURE"))
        from minio import Minio

        client = Minio(
            endpoint,
            access_key=os.environ.get("MINIO_ACCESS_KEY") or None,
            secret_key=os.environ.get("MINIO_SECRET_KEY") or None,
            secure=True,
        )
        report = verify_inventory(client, args.inventory)
        encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.report:
            with args.report.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(encoded)
    except (ImportError, OSError, TypeError, ValueError, KeyError) as exc:
        parser.exit(2, f"Upload verification failed: {exc}\n")
    print(encoded, end="")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
