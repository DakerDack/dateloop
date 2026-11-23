"""Build a bounded MinIO upload inventory for the C-contract publication."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def add_file(package: Path, files: list[dict[str, object]], local_path: Path, object_path: str, prefix: str) -> None:
    relative = local_path.relative_to(package).as_posix()
    size = local_path.stat().st_size
    digest = sha256_file(local_path)
    files.append({
        "path": relative,
        "object_path": object_path,
        "bytes": size,
        "sha256": digest,
        "s3_key": f"{prefix.rstrip('/')}/{object_path}",
    })


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--platform-ids", type=Path, required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--dataset-alias", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prefix", required=True)
    args = parser.parse_args()

    package = args.package.resolve()
    publication = package / "publication"
    if not (publication / "manifest.json").is_file():
        raise SystemExit("publication/manifest.json is missing")
    manifest = json.loads((publication / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("dataset_id") != args.dataset_id:
        raise SystemExit("publication manifest dataset_id does not match")

    platform_target = package / "platform_ids.csv"
    shutil.copyfile(args.platform_ids, platform_target)
    with platform_target.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != len(manifest["rows"]):
        raise SystemExit("platform ID registry does not cover the publication manifest")

    lock = publication / "locked_test_list.json"
    lock_hash = hashlib.sha256(lock.read_bytes()).hexdigest()
    metadata = {
        "schema_version": "a-formal-release-record-v1",
        "dataset_id": args.dataset_id,
        "dataset_alias": args.dataset_alias,
        "formal_freeze": True,
        "formal_v0_ready": False,
        "human_review_confirmed": True,
        "source_predictions_are_not_human_truth": True,
        "counts": {"total": len(manifest["rows"]), "train": sum(r["split"] == "train" for r in manifest["rows"]), "val": sum(r["split"] == "val" for r in manifest["rows"]), "locked_test": sum(r["split"] == "locked_test" for r in manifest["rows"])},
        "locked_test_list_sha256": f"sha256:{lock_hash}",
        "manifest_sha256": f"sha256:{sha256_file(publication / 'manifest.json')}",
        "platform_ids_sha256": f"sha256:{sha256_file(platform_target)}",
        "external_gates_pending": ["formal object GET/SHA", "B formal training and validation", "C native adapter integration"],
    }
    metadata_path = package / "formal_release_record.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    files: list[dict[str, object]] = []
    for directory in (package / "yolo", package / "ocr"):
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                add_file(package, files, path, path.relative_to(package).as_posix(), args.prefix)
    for name in ("manifest.json", "dataset_version_draft.json", "locked_test_list.json", "locked_test_list.json.sha256"):
        add_file(package, files, publication / name, name, args.prefix)
    for path in sorted((publication / "annotations").glob("*.json")):
        add_file(package, files, path, f"annotations/{path.name}", args.prefix)
    for name in ("platform_ids.csv", "formal_release_record.json"):
        add_file(package, files, package / name, name, args.prefix)

    files.sort(key=lambda item: str(item["object_path"]))
    inventory = {
        "schema_version": "formal-upload-inventory.v2",
        "dataset_id": args.dataset_id,
        "dataset_alias": args.dataset_alias,
        "formal_freeze": True,
        "object_prefix": args.prefix.rstrip("/") + "/",
        "file_count": len(files),
        "total_bytes": sum(int(item["bytes"]) for item in files),
        "files": files,
    }
    args.output.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"dataset_id": args.dataset_id, "file_count": len(files), "total_bytes": inventory["total_bytes"], "inventory": str(args.output)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
