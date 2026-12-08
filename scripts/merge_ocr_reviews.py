"""Apply explicitly confirmed OCR transcriptions to the current review table."""

import argparse
import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path

if __package__:
    from .refresh_ocr_review import active_detection, csv_rows, unique_index
else:
    from refresh_ocr_review import active_detection, csv_rows, unique_index


CONFIRMATION_FIELDS = ("confirmed_transcription", "reviewer", "reviewed_at")
BATCH_FIELDS = {"review_id", "annotation_id", "region_id", "result_sha256", "crop_sha256", *CONFIRMATION_FIELDS}
BASE_FIELDS = {"review_id", "annotation_id", "annotation_region_id", "crop_path", "crop_sha256",
               "confirmed_transcription", "review_status"}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def validated_rows(path, required):
    rows = csv_rows(path)
    if not rows or any(not required <= row.keys() or None in row or None in row.values() for row in rows):
        raise ValueError(f"{path.name}: missing or malformed OCR review rows")
    return rows


def validate_batch_row(row, target, task, crop_root):
    rid, region = row["review_id"], row["region_id"]
    label = f"{rid}/{region}"
    text, reviewer, when = (row[field] for field in CONFIRMATION_FIELDS)
    if not text.strip() or any(c in text for c in "\t\r\n") or not reviewer.strip():
        raise ValueError(f"missing or invalid OCR text or reviewer: {label}")
    try:
        stamp = datetime.fromisoformat(when.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid OCR review time: {label}") from exc
    if stamp.utcoffset() is None:
        raise ValueError(f"OCR review time requires an explicit timezone: {label}")

    annotation = active_detection(task, rid)
    result = json.dumps(annotation["result"], sort_keys=True, separators=(",", ":"),
                        ensure_ascii=False, allow_nan=False).encode("utf-8")
    if (row["annotation_id"] != str(annotation["id"]) or target["annotation_id"] != row["annotation_id"]
            or row["result_sha256"] != sha256(result)
            or sum(r.get("id") == region and r.get("type") == "rectanglelabels"
                   for r in annotation["result"]) != 1):
        raise ValueError(f"OCR review refers to a different annotation result: {label}")

    relative = Path(target["crop_path"])
    if len(relative.parts) != 2 or relative.parts[0] != "ocr_crops" or relative.suffix != ".png":
        raise ValueError(f"invalid OCR crop path: {label}")
    if row["crop_sha256"] != target["crop_sha256"] or row["crop_sha256"] != sha256((crop_root / relative).read_bytes()):
        raise ValueError(f"OCR review refers to different crop bytes: {label}")
    if target["review_status"] == "accepted" and target["confirmed_transcription"] != text:
        raise ValueError(f"OCR review conflicts with an existing confirmation: {label}")


def merge(export_path, current_csv, batch_csv, output):
    if current_csv.parent.resolve() != output.parent.resolve():
        raise ValueError("save the new table beside the current OCR crop directory")
    rows = validated_rows(current_csv, BASE_FIELDS)
    targets = unique_index(rows, lambda r: (r["review_id"], r["annotation_region_id"]))
    submitted = validated_rows(batch_csv, BATCH_FIELDS)
    entries = unique_index(submitted, lambda r: (r["review_id"], r["region_id"]))
    complete = [(key, row) for key, row in entries.items() if any(row[field] for field in CONFIRMATION_FIELDS)]
    if not complete:
        raise ValueError("no completed OCR review rows")

    raw_export = export_path.read_bytes()
    summary = json.loads((current_csv.parent / "summary.json").read_bytes())
    if summary["detection_export_sha256"] != sha256(raw_export):
        raise ValueError("current OCR table requires the detection export used to generate it")
    tasks = unique_index(json.loads(raw_export.decode("utf-8-sig")), lambda t: t["data"]["review_id"])
    updated = 0
    for (rid, region), row in complete:
        if (rid, region) not in targets or rid not in tasks:
            raise ValueError(f"unknown OCR review region: {rid}/{region}")
        target = targets[rid, region]
        validate_batch_row(row, target, tasks[rid], current_csv.parent)
        if target["review_status"] != "accepted":
            target.update({field: row[field] for field in CONFIRMATION_FIELDS}, review_status="accepted")
            updated += 1

    fields = list(dict.fromkeys((*rows[0], *CONFIRMATION_FIELDS)))
    with output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return {"confirmed_rows": len(complete), "newly_accepted": updated,
            "accepted_total": sum(row["review_status"] == "accepted" for row in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("detection-export", "current-ocr-review", "batch-csv", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    try:
        summary = merge(args.detection_export, args.current_ocr_review, args.batch_csv, args.output)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f"OCR review merge failed: {exc}\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
