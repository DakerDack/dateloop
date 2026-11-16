"""Regenerate OCR review crops from a Label Studio detection export."""

import argparse
import csv
import hashlib
import json
import math
import re
import tempfile
from collections import Counter
from pathlib import Path

from PIL import Image

if __package__:
    from .check_review_readiness import read_exclusions, retained_images
else:
    from check_review_readiness import read_exclusions, retained_images

FIELDS = (
    "crop_id", "review_id", "source_image", "annotation_index", "crop_path",
    "source_transcription", "confirmed_transcription", "review_status", "note",
    "annotation_id", "annotation_region_id", "crop_bounds", "crop_sha256",
    "reviewer", "reviewed_at",
)


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def unique_index(rows, key_for):
    index = {}
    for row in rows:
        key = key_for(row)
        if key in index:
            raise ValueError(f"duplicate record: {key}")
        index[key] = row
    return index


def previous_key(row):
    region_id = row.get("annotation_region_id") or f"b{int(row['annotation_index']):04d}"
    return row["review_id"], region_id


def pixel_edge(value, rounding):
    integer = round(value)
    return integer if abs(value - integer) < 1e-7 else rounding(value)


def crop_bounds(region, size):
    width, height = size
    value = region["value"]
    if (
        region.get("image_rotation", 0) != 0
        or value.get("rotation", 0) != 0
        or value.get("rectanglelabels") != ["date_region"]
        or (region.get("original_width"), region.get("original_height")) != size
    ):
        raise ValueError("unexpected label, rotation, or original dimensions")
    x, y, w, h = (value[key] for key in ("x", "y", "width", "height"))
    if not all(type(n) in (int, float) and math.isfinite(n) for n in (x, y, w, h)):
        raise ValueError("non-finite rectangle coordinate")
    if not (0 <= x < x + w <= 100.0000001 and 0 <= y < y + h <= 100.0000001):
        raise ValueError("rectangle outside the image or with zero area")
    x1 = pixel_edge(x * width / 100, math.floor)
    y1 = pixel_edge(y * height / 100, math.floor)
    x2 = pixel_edge((x + w) * width / 100, math.ceil)
    y2 = pixel_edge((y + h) * height / 100, math.ceil)
    pad_x = max(2, math.ceil((x2 - x1) * 0.04))
    pad_y = max(2, math.ceil((y2 - y1) * 0.12))
    return max(0, x1 - pad_x), max(0, y1 - pad_y), min(width, x2 + pad_x), min(height, y2 + pad_y)


def identical_crop(crop, previous_path):
    with Image.open(previous_path) as previous:
        return previous.size == crop.size and previous.convert("RGB").tobytes() == crop.tobytes()


def active_detection(task, review_id):
    active = [annotation for annotation in task["annotations"] if annotation.get("was_cancelled") is False]
    if len(active) != 1 or type(active[0]["id"]) is not int or active[0]["id"] <= 0:
        raise ValueError(f"expected one active detection annotation: {review_id}")
    return active[0]


def refresh(export_path, label_studio_dir, previous_csv, output, exclusions=()):
    if output.exists():
        raise FileExistsError(f"choose a new output directory: {output}")
    images = unique_index(csv_rows(label_studio_dir / "image_index.csv"), lambda row: row["review_id"])
    retained = retained_images(images, exclusions)
    previous = unique_index(csv_rows(previous_csv), previous_key)
    export_bytes = export_path.read_bytes()
    tasks = json.loads(export_bytes.decode("utf-8-sig"))
    if not isinstance(tasks, list) or not retained:
        raise ValueError("expected a Label Studio task list and nonempty image index")
    rows, seen = [], set()
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".ocr-review-") as temp:
        stage = Path(temp) / "review"
        crops = stage / "ocr_crops"
        crops.mkdir(parents=True)
        for task in tasks:
            data = task["data"]
            review_id = data["review_id"]
            if not re.fullmatch(r"[A-Za-z0-9_-]+", review_id) or review_id in seen:
                raise ValueError(f"invalid or duplicate task: {review_id}")
            seen.add(review_id)
            source = images[review_id]
            filename = source["image_file"]
            if data["source_image"] != source["archive_path"] or filename != f"{review_id}.jpg":
                raise ValueError(f"image identity mismatch: {review_id}")
            if review_id in exclusions:
                continue
            annotation = active_detection(task, review_id)
            rectangles = [r for r in annotation["result"] if r["type"] == "rectanglelabels"]
            regions = unique_index(rectangles, lambda r: r["id"])
            if not regions:
                raise ValueError(f"expected at least one date region: {review_id}")
            with Image.open(label_studio_dir / "images" / filename) as source_image:
                image = source_image.convert("RGB")
                if image.size != (int(source["oriented_width"]), int(source["oriented_height"])):
                    raise ValueError(f"image dimensions changed: {review_id}")
                for index, (region_id, region) in enumerate(regions.items(), 1):
                    try:
                        bounds = crop_bounds(region, image.size)
                    except (KeyError, TypeError, ValueError) as exc:
                        raise ValueError(f"{review_id}/{region_id}: {exc}") from exc
                    region_key = hashlib.sha256(region_id.encode("utf-8")).hexdigest()[:24]
                    crop_id = f"{review_id}_{region_key}"
                    target = crops / f"{crop_id}.png"
                    if target.exists():
                        raise ValueError(f"duplicate output crop: {crop_id}")
                    crop = image.crop(bounds)
                    crop.save(target)
                    old = previous.get((review_id, region_id))
                    if old and not identical_crop(crop, previous_csv.parent / old["crop_path"]):
                        old = None
                    text = old["confirmed_transcription"] if old and old["review_status"] == "accepted" else ""
                    accepted = bool(text.strip()) and not any(c in text for c in "\t\r\n")
                    rows.append({
                        "crop_id": crop_id,
                        "review_id": review_id,
                        "source_image": Path(source["archive_path"]).name,
                        "annotation_index": index,
                        "crop_path": f"ocr_crops/{target.name}",
                        "source_transcription": old["source_transcription"] if old else "",
                        "confirmed_transcription": text if accepted else "",
                        "review_status": "accepted" if accepted else "unreviewed",
                        "note": old.get("note", "") if accepted else "",
                        "annotation_id": annotation["id"],
                        "annotation_region_id": region_id,
                        "crop_bounds": json.dumps(bounds, separators=(",", ":")),
                        "crop_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                        "reviewer": old.get("reviewer", "") if accepted else "",
                        "reviewed_at": old.get("reviewed_at", "") if accepted else "",
                    })
        missing = retained.keys() - seen
        if missing:
            raise ValueError(f"export missing {len(missing)} images, including {min(missing)}")
        with (stage / "ocr_review.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        counts = Counter(row["review_status"] for row in rows)
        summary = {
            "detection_export_sha256": hashlib.sha256(export_bytes).hexdigest(),
            "images": len(retained),
            "crops": len(rows),
            "transcriptions_carried_forward": counts["accepted"],
            "transcriptions_pending": counts["unreviewed"],
            "detection_review_updated": False,
        }
        if exclusions:
            summary["excluded_images"] = len(exclusions)
        (stage / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        stage.rename(output)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detection-export", type=Path, required=True)
    parser.add_argument("--label-studio-dir", type=Path, required=True)
    parser.add_argument("--previous-ocr-review", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--excluded-images", type=Path, help="CSV of images explicitly excluded by a reviewer")
    args = parser.parse_args()
    try:
        summary = refresh(args.detection_export, args.label_studio_dir, args.previous_ocr_review, args.output,
                          read_exclusions(args.excluded_images))
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f"OCR review refresh failed: {exc}\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
