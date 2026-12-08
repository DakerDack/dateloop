"""Check A's review records against the Label Studio export before dataset freeze."""

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

DEFAULT_REVIEW_DIR = Path(__file__).resolve().parents[1] / "data" / "review"
DETECTION_FIELDS = ("review_id", "annotation_id", "result_sha256", "review_status", "reviewer", "reviewed_at")


def read_csv(path, required_fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if not required_fields <= set(reader.fieldnames or []):
            raise ValueError(f"{path.name}: missing required columns")
        rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError(f"{path.name}: malformed row")
    return rows


def read_groups(path, issues, exclusions=()):
    groups = {}
    for row in read_csv(path, {"review_id", "archive_path", "group_id", "group_review_status"}):
        review_id = row["review_id"]
        if not review_id.strip() or review_id in groups or not row["archive_path"].strip():
            issues.append(("invalid_or_duplicate_image", review_id))
            continue
        groups[review_id] = row["archive_path"]
        if review_id not in exclusions and (not row["group_id"].strip() or row["group_review_status"] != "accepted"):
            issues.append(("group_unreviewed", review_id))
    groups = retained_images(groups, exclusions)
    if not groups:
        issues.append(("empty_image_registry", path.name))
    return groups


def check_ocr(path, groups, issues, exclusions=()):
    rows = read_csv(path, {"crop_id", "review_id", "crop_path", "confirmed_transcription", "review_status"})
    seen = set()
    for row in rows:
        if row["review_id"] in exclusions:
            continue
        crop_id, transcript = row["crop_id"], row["confirmed_transcription"]
        if not crop_id.strip() or crop_id in seen or row["review_id"] not in groups:
            issues.append(("invalid_or_duplicate_crop", crop_id))
        seen.add(crop_id)
        if row["review_status"] != "accepted" or not transcript.strip() or any(c in transcript for c in "\t\n\r"):
            issues.append(("ocr_unreviewed_or_invalid", crop_id))
        if not (path.parent / row["crop_path"]).is_file():
            issues.append(("missing_crop", crop_id))
    if not seen:
        issues.append(("empty_ocr_registry", path.name))
    return sum(row["review_id"] not in exclusions for row in rows)


def detection_records(export_path, groups, issues, exclusions=()):
    if not export_path.is_file():
        issues.append(("missing_reviewed_detection_export", str(export_path)))
        return {}
    tasks = json.loads(export_path.read_text(encoding="utf-8-sig"))
    if not isinstance(tasks, list):
        raise ValueError(f"{export_path.name}: expected list of tasks")
    records, seen = {}, set()
    for task in tasks:
        data = task.get("data") if isinstance(task, dict) else None
        if not isinstance(data, dict) or not isinstance(data.get("review_id"), str):
            issues.append(("invalid_detection_task", str(task.get("id")) if isinstance(task, dict) else "unknown"))
            continue
        review_id = data["review_id"]
        if review_id in exclusions:
            continue
        if review_id not in groups or review_id in seen or data.get("source_image") != groups[review_id]:
            issues.append(("unexpected_or_duplicate_task", review_id))
            continue
        seen.add(review_id)
        annotations = task.get("annotations")
        if not isinstance(annotations, list) or not all(isinstance(a, dict) for a in annotations):
            issues.append(("invalid_detection_annotations", review_id))
            continue
        active = [annotation for annotation in annotations if annotation.get("was_cancelled") is False]
        if len(active) != 1:
            issues.append(("detection_unreviewed_or_ambiguous", review_id))
            continue
        annotation_id, result = active[0].get("id"), active[0].get("result")
        if (
            type(annotation_id) is not int
            or annotation_id <= 0
            or not isinstance(result, list)
            or not result
            or not all(isinstance(region, dict) for region in result)
        ):
            issues.append(("invalid_detection_annotation", review_id))
            continue
        canonical_result = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        records[review_id] = (str(annotation_id), hashlib.sha256(canonical_result.encode("utf-8")).hexdigest())
    for review_id in sorted(groups.keys() - seen):
        issues.append(("missing_detection_task", review_id))
    return records


def has_review_provenance(row):
    if not row.get("reviewer", "").strip():
        return False
    try:
        reviewed_at = datetime.fromisoformat(row.get("reviewed_at", "").replace("Z", "+00:00"))
    except ValueError:
        return False
    return reviewed_at.utcoffset() is not None


def read_exclusions(path):
    if path is None:
        return {}
    fields = ("reason", "reviewer", "reviewed_at")
    records = {}
    for row in read_csv(path, {"review_id", *fields}):
        rid = row["review_id"]
        if not rid.strip() or rid in records or not row["reason"].strip() or not has_review_provenance(row):
            raise ValueError(f"invalid or duplicate reviewed exclusion: {rid}")
        records[rid] = {field: row[field] for field in fields}
    return records


def retained_images(images, exclusions):
    unknown = set(exclusions) - images.keys()
    if unknown:
        raise ValueError(f"reviewed exclusions contain unknown images: {', '.join(sorted(unknown))}")
    return {rid: row for rid, row in images.items() if rid not in exclusions}


def check_detection_reviews(path, records, groups, issues, exclusions=()):
    if not path.is_file():
        issues.append(("missing_detection_review_log", str(path)))
        return 0
    accepted, seen = set(), set()
    for row in read_csv(path, set(DETECTION_FIELDS) - {"reviewer", "reviewed_at"}):
        review_id = row["review_id"]
        if review_id in exclusions:
            continue
        if review_id not in groups or review_id in seen:
            issues.append(("unexpected_or_duplicate_detection_review", review_id))
            continue
        seen.add(review_id)
        if row["review_status"] != "accepted":
            issues.append(("detection_review_pending", review_id))
        elif records.get(review_id) != (row["annotation_id"], row["result_sha256"]):
            issues.append(("detection_review_export_mismatch", review_id))
        elif not has_review_provenance(row):
            issues.append(("detection_review_missing_provenance", review_id))
        else:
            accepted.add(review_id)
    for review_id in sorted(groups.keys() - seen):
        issues.append(("missing_detection_review", review_id))
    return len(accepted)


def main():
    # Keep subprocess JSON output stable on Windows locales such as cp936.
    # Review reports contain Chinese text, while callers consume UTF-8.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-dir", type=Path, default=DEFAULT_REVIEW_DIR)
    parser.add_argument("--detection-export", type=Path, help="Label Studio JSON with task data and annotations")
    parser.add_argument("--detection-review-log", type=Path, help="Path to detection review CSV")
    parser.add_argument("--excluded-images", type=Path, help="CSV of images explicitly excluded by a reviewer")
    parser.add_argument("--prepare-detection-review", action="store_true", help="Create an unreviewed log from the export")
    args = parser.parse_args()
    review = args.review_dir
    export = args.detection_export or review / "label_studio_reviewed.json"
    log = args.detection_review_log or review / "detection_review.csv"
    issues = []
    image_count = crop_count = accepted = 0
    exclusions = {}
    try:
        exclusions = read_exclusions(args.excluded_images)
        groups = read_groups(review / "image_groups.csv", issues, exclusions)
        image_count = len(groups)
        export_issues = []
        records = detection_records(export, groups, export_issues, exclusions)
        if args.prepare_detection_review:
            issues = [issue for issue in issues if issue[0] != "group_unreviewed"] + export_issues
            if not issues:
                with log.open("x", encoding="utf-8", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(DETECTION_FIELDS)
                    writer.writerows((review_id, *records[review_id], "unreviewed", "", "") for review_id in groups)
                print(json.dumps({"detection_review_log": str(log), "unreviewed": len(records)}))
                return 0
        else:
            issues.extend(export_issues)
            accepted = check_detection_reviews(log, records, groups, issues, exclusions)
            crop_count = check_ocr(review / "ocr_review.csv", groups, issues, exclusions)
    except (OSError, ValueError, csv.Error) as exc:
        issues.append(("input_error", str(exc)))
    report = {
        "ready": not issues,
        "images": image_count,
        "ocr_crops": crop_count,
        "detection_images_accepted": accepted,
        "issues_by_type": dict(Counter(kind for kind, _ in issues)),
        "examples": issues[:20],
        "note": "Review coverage only. Verify crop lineage, geometry, group isolation, split and loader separately.",
    }
    if exclusions:
        report["excluded_images"] = len(exclusions)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
