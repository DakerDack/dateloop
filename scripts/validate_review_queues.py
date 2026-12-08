#!/usr/bin/env python3
"""Validate the local detection and OCR review queues without changing them."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def validate_detection(queue_dir: Path, review_csv: Path, image_index: Path) -> dict:
    ids = queue_dir.joinpath("review_ids.txt").read_text(encoding="utf-8-sig").split()
    review = {row["review_id"]: row for row in read_csv(review_csv)}
    images = {row["review_id"]: row for row in read_csv(image_index)}
    errors = []
    if len(ids) != len(set(ids)):
        errors.append("detection queue contains duplicate review IDs")
    for review_id in ids:
        if review_id not in review:
            errors.append(f"detection queue ID is absent from review CSV: {review_id}")
        elif review[review_id].get("review_status") == "accepted":
            errors.append(f"detection queue contains an accepted row: {review_id}")
        if review_id not in images:
            errors.append(f"detection queue ID is absent from image index: {review_id}")
        else:
            image = image_index.parent / "images" / images[review_id]["image_file"]
            if not image.is_file():
                errors.append(f"detection image is missing: {image}")
    return {"rows": len(ids), "errors": errors}


def validate_ocr(manifest: Path, review_csv: Path) -> dict:
    document = json.loads(manifest.read_text(encoding="utf-8"))
    rows = read_csv(review_csv)
    review = {(row["review_id"], row["annotation_region_id"]): row for row in rows}
    items = document.get("rows", [])
    errors = []
    keys = [(item["review_id"], item["region_id"]) for item in items]
    if len(keys) != len(set(keys)):
        errors.append("OCR queue contains duplicate review regions")
    for item in items:
        key = (item["review_id"], item["region_id"])
        if key not in review:
            errors.append(f"OCR queue region is absent from review CSV: {key[0]}/{key[1]}")
        elif review[key].get("review_status") == "accepted":
            errors.append(f"OCR queue contains an accepted row: {key[0]}/{key[1]}")
        target = review_csv.parent / review.get(key, {}).get("crop_path", "")
        if not target.is_file():
            errors.append(f"OCR crop is missing: {key[0]}/{key[1]}")
    return {"rows": len(items), "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detection-queue", type=Path, default=Path("data/review/detection_batch_001_20261116"))
    parser.add_argument("--detection-review", type=Path, default=Path("data/review/detection_review.csv"))
    parser.add_argument("--image-index", type=Path, default=Path("data/label_studio/image_index.csv"))
    parser.add_argument("--ocr-manifest", type=Path, default=Path("data/review/ocr_batch_001_20261117/manifest.json"))
    parser.add_argument("--ocr-review", type=Path, default=Path("data/review/ocr_from_ls_20261111/ocr_review.csv"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = {
        "schema_version": "review-queue-validation.v1",
        "read_only": True,
        "detection": validate_detection(args.detection_queue, args.detection_review, args.image_index),
        "ocr": validate_ocr(args.ocr_manifest, args.ocr_review),
    }
    report["ready"] = not report["detection"]["errors"] and not report["ocr"]["errors"]
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
