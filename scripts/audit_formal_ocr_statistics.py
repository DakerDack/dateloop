"""Verify frozen OCR labels and crops and report train/val character counts."""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from pathlib import Path

from check_formal_upload_inventory import sha256_file


SPLITS = ("train", "val", "locked_test")


def verified_path(root: Path, name: str, files: dict) -> Path:
    path = (root / name).resolve()
    if not path.is_relative_to(root) or name not in files:
        raise ValueError(f"File is outside the package inventory: {name}")
    entry = files[name]
    if path.stat().st_size != entry["bytes"] or sha256_file(path) != entry["sha256"]:
        raise ValueError(f"File bytes differ from the inventory: {name}")
    return path


def read_labels(path: Path) -> dict[str, str]:
    labels = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        crop, separator, text = line.partition("\t")
        if crop.startswith("images/"):
            crop = f"ocr/{crop}"
        if not separator or not crop.startswith("ocr/images/") or not text.strip() or crop in labels:
            raise ValueError(f"Invalid or duplicate label at {path.name}:{line_number}")
        labels[crop] = text
    return labels


def summarize(texts: list[str]) -> dict:
    characters = Counter("".join(texts))
    formats = Counter("".join("9" if c.isdecimal() else "A" if c.isalpha() else c for c in text) for text in texts)
    lengths = [len(text) for text in texts]
    return {
        "crop_count": len(texts),
        "character_counts": dict(sorted(characters.items())),
        "format_counts": dict(sorted(formats.items())),
        "length": {"min": min(lengths), "max": max(lengths), "mean": round(statistics.mean(lengths), 2)},
    }


def audit(root: Path) -> dict:
    root = root.resolve()
    inventory = json.loads((root / "upload_inventory_full.json").read_text(encoding="utf-8"))
    files = {entry["path"]: entry for entry in inventory["files"]}
    if inventory["schema_version"] != "formal-upload-inventory.v2" or len(files) != len(inventory["files"]):
        raise ValueError("Expected a formal inventory with unique paths")
    path = verified_path(root, "publication/manifest.json", files)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest["dataset_id"] != inventory["dataset_id"]:
        raise ValueError("Manifest dataset does not match the inventory")
    handoff = json.loads((root / "handoff_manifest_local.json").read_text(encoding="utf-8"))
    local_rows = {row["image_path"]: row for row in handoff["rows"]}
    if len(local_rows) != len(handoff["rows"]) or len(local_rows) != len(manifest["rows"]):
        raise ValueError("Local and published sample counts differ or contain duplicate image paths")

    expected = {split: {} for split in SPLITS}
    seen_crops: set[str] = set()
    for row in manifest["rows"]:
        image_path = row["image_uri"].split("/yolo/", 1)[-1]
        local = local_rows.pop(f"yolo/{image_path}")
        split = row["split"]
        if split != local["split"]:
            raise ValueError("Local and published sample splits differ")
        annotation_name = row["annotation_uri"].rsplit("/", 1)[-1]
        annotation_path = verified_path(root, f"publication/annotations/{annotation_name}", files)
        annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
        if (
            annotation["review_status"] != "accepted"
            or annotation["sample_id"] != row["sample_id"]
            or annotation["annotation_sha256"] != row["annotation_sha256"]
            or [item["raw_text"] for item in annotation["ocr"]] != [item["text"] for item in local["ocr_paths"]]
        ):
            raise ValueError("Accepted OCR annotation differs from the frozen handoff")

        for crop in local["ocr_paths"]:
            crop_name = crop["path"]
            if crop_name in seen_crops:
                raise ValueError("OCR crop appears more than once")
            verified_path(root, crop_name, files)
            if crop["sha256"] != files[crop_name]["sha256"]:
                raise ValueError("OCR crop hash differs from the frozen handoff")
            seen_crops.add(crop_name)
            expected[split][crop_name] = crop["text"]

    inventory_crop_paths = {name for name in files if name.startswith("ocr/images/")}
    if seen_crops != inventory_crop_paths or len(seen_crops) != handoff["counts"]["ocr_crops_total"]:
        raise ValueError("Inventory and accepted annotation crop coverage differ")

    for split in SPLITS:
        labels = read_labels(verified_path(root, f"ocr/{split}.txt", files))
        if not labels or labels != expected[split]:
            raise ValueError(f"{split} label list differs from the accepted OCR annotations")

    return {
        "verification": {"accepted_sample_annotations_checked": len(manifest["rows"]),
                         "crop_bytes_checked": len(seen_crops), "label_lists_checked": len(SPLITS)},
        "crop_count": len(seen_crops),
        "format_key": "9 = decimal digit, A = letter, other characters retained",
        "by_split": {"train": summarize(list(expected["train"].values())),
                     "val": summarize(list(expected["val"].values())),
                     "locked_test": {"crop_count": len(expected["locked_test"])}},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.package)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
