"""Verify every local file recorded in a formal MinIO upload inventory."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    args = parser.parse_args()
    inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
    errors = []
    total = 0
    for item in inventory["files"]:
        path = args.package / item["path"]
        if not path.is_file():
            errors.append({"path": item["path"], "reason": "missing"})
            continue
        observed_size = path.stat().st_size
        observed_sha = sha256_file(path)
        total += observed_size
        if observed_size != item["bytes"]:
            errors.append({"path": item["path"], "reason": "size", "expected": item["bytes"], "observed": observed_size})
        elif observed_sha != item["sha256"]:
            errors.append({"path": item["path"], "reason": "sha256", "expected": item["sha256"], "observed": observed_sha})
    report = {
        "status": "failed" if errors else "passed",
        "dataset_id": inventory["dataset_id"],
        "file_count": len(inventory["files"]),
        "expected_bytes": inventory["total_bytes"],
        "observed_bytes": total,
        "error_count": len(errors),
        "errors": errors[:100],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
