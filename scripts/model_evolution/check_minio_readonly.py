"""B-side read-only HTTPS smoke check for C's shared MinIO.

Never prints or persists credentials, never uploads/deletes objects and never
treats a successful smoke as a formal V0 dataset acceptance. Do not disable
TLS certificate validation to make this test pass.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

BUCKET = "dateloop-data"
OBJECT_KEY = "_smoke/readonly-check.txt"
EXPECTED_SHA256 = "f915fdf3b2cbe59f976fc8a11e6230fb1975760f4632ea5199af32ebec397f9b"
MAX_BYTES = 16 * 1024 * 1024


def normalized_https_endpoint(raw):
    value = (raw or "").strip()
    if not value:
        raise ValueError("MINIO_ENDPOINT missing")
    if "://" not in value:
        value = "https://" + value
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment):
        raise ValueError("MINIO_ENDPOINT must be an HTTPS host, without credentials or a path")
    return parsed.netloc


def check_object(client):
    """Only uses GET; in particular does not PUT, DELETE or modify test data."""
    report = {
        "check": "b-minio-readonly-https-v1",
        "bucket": BUCKET,
        "key": OBJECT_KEY,
        "expected_sha256": EXPECTED_SHA256,
        "status": "failed",
        "tls_required": True,
        "dataset_frozen": False,
        "formal_v0_ready": False,
    }
    response = None
    try:
        response = client.get_object(BUCKET, OBJECT_KEY)
        digest = hashlib.sha256()
        size = 0
        while True:
            block = response.read(1024 * 1024)
            if not block:
                break
            size += len(block)
            if size > MAX_BYTES:
                raise ValueError("test object exceeds maximum allowed bytes")
            digest.update(block)
        actual = digest.hexdigest()
        report["read_bytes"] = size
        report["actual_sha256"] = actual
        if actual != EXPECTED_SHA256:
            raise ValueError("object SHA-256 mismatch")
        report["status"] = "passed"
    except Exception as exc:
        # Deliberately do not include exception messages: SDK errors can
        # contain endpoints or request details. Never log credentials.
        report["error_type"] = type(exc).__name__
    finally:
        if response is not None:
            response.close()
            release = getattr(response, "release_conn", None)
            if callable(release):
                release()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-out", type=Path,
                        help="write a new private evidence file, refuse overwrite")
    args = parser.parse_args(argv)
    if os.environ.get("MINIO_SECURE", "").lower() != "true":
        raise SystemExit("ERROR: MINIO_SECURE=true is required")
    endpoint = normalized_https_endpoint(os.environ.get("MINIO_ENDPOINT"))
    access = os.environ.get("MINIO_ACCESS_KEY", "")
    secret = os.environ.get("MINIO_SECRET_KEY", "")
    if not access or not secret:
        raise SystemExit("ERROR: MINIO_ACCESS_KEY and MINIO_SECRET_KEY must be set")

    from minio import Minio

    # Minio's default urllib3 HTTPS client verifies server certificates.
    # Never set cert_reqs=CERT_NONE or bypass this with verify=False.
    client = Minio(endpoint, access_key=access, secret_key=secret, secure=True)
    result = check_object(client)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        with args.json_out.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
