"""Prepare an offline detection review packet and verify returned review records."""

import argparse
import csv
import json
import os
import re
from pathlib import Path
from urllib.parse import quote

if __package__:
    from .check_review_readiness import DETECTION_FIELDS, detection_records, has_review_provenance, read_csv
else:
    from check_review_readiness import DETECTION_FIELDS, detection_records, has_review_provenance, read_csv


def index_rows(rows):
    index = {}
    for row in rows:
        rid = row["review_id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", rid) or rid in index:
            raise ValueError(f"invalid or duplicate review ID: {rid!r}")
        index[rid] = row
    if not index:
        raise ValueError("review input has no rows")
    return index


def load_snapshot(image_index, export_path):
    images = index_rows(read_csv(image_index, {"review_id", "archive_path", "image_file"}))
    issues = []
    records = detection_records(export_path, {rid: row["archive_path"] for rid, row in images.items()}, issues)
    if issues:
        raise ValueError(f"export differs from the image registry: {issues[0]}")
    return images, records


def prepare(args):
    if not 1 <= args.port <= 65535:
        raise ValueError("Label Studio port must be between 1 and 65535")
    export_bytes = args.export.read_bytes()
    images, records = load_snapshot(args.image_index, args.export)
    if args.export.read_bytes() != export_bytes:
        raise ValueError("Label Studio export changed while preparing the packet")
    selections = args.review_ids.read_text(encoding="utf-8-sig").split()
    if not selections or len(selections) != len(set(selections)) or set(selections) - images.keys():
        raise ValueError("review IDs must be nonempty, unique and present in the export")
    notes = json.loads(args.notes.read_bytes()) if args.notes else {}
    if not isinstance(notes, dict) or any(not isinstance(note, str) for note in notes.values()) or notes.keys() - set(selections):
        raise ValueError("review notes must map selected review IDs to text")
    tasks = {task["data"]["review_id"]: task for task in json.loads(export_bytes)}
    packet = []
    for rid in selections:
        file_name = images[rid]["image_file"]
        if file_name != f"{rid}.jpg":
            raise ValueError(f"unexpected image file name: {rid}")
        path = args.image_index.parent / "images" / file_name
        if not path.is_file():
            raise ValueError(f"missing original: {rid}")
        relative = os.path.relpath(path, args.output.parent).replace(os.sep, "/")
        task = tasks[rid]
        annotation = next(a for a in task["annotations"] if a.get("was_cancelled") is False)
        boxes = []
        for region in annotation["result"]:
            if region["type"] != "rectanglelabels":
                continue
            value = region["value"]
            box = [value[key] for key in ("x", "y", "width", "height")]
            x, y, width, height = box
            if (value["rectanglelabels"] != ["date_region"] or value.get("rotation", 0) != 0
                    or region.get("image_rotation", 0) != 0 or not 0 <= x < x + width <= 100.0000001
                    or not 0 <= y < y + height <= 100.0000001):
                raise ValueError(f"invalid date box in export: {rid}")
            boxes.append(box)
        if not boxes:
            raise ValueError(f"export has no date box to display: {rid}")
        annotation_id, digest = records[rid]
        if str(annotation["id"]) != annotation_id:
            raise ValueError(f"export changed while preparing packet: {rid}")
        packet.append({"review_id": rid, "annotation_id": annotation_id, "result_sha256": digest,
                       "image": quote(relative, safe="/"), "boxes": boxes, "note": notes.get(rid, ""),
                       "label_studio": f"http://127.0.0.1:{args.port}/projects/{int(task['project'])}/data?task={int(task['id'])}"})

    template = Path(__file__).with_name("detection_review_packet.html").read_text(encoding="utf-8")
    payload = json.dumps({"rows": packet, "columns": DETECTION_FIELDS}, separators=(",", ":"), allow_nan=False)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(template.replace("__DATELOOP_DATA__", payload.replace("<", "\\u003c")))
    return len(packet)


def merge(args):
    _, records = load_snapshot(args.image_index, args.export)
    fields = set(DETECTION_FIELDS)
    existing = index_rows(read_csv(args.review_log, fields))
    columns = list(next(iter(existing.values())))
    submitted = index_rows(read_csv(args.batch_csv, fields))
    if set(existing) != records.keys():
        raise ValueError("review register does not cover the current export")
    for rid, row in submitted.items():
        identity = row["annotation_id"], row["result_sha256"]
        if row["review_status"] != "accepted" or not has_review_provenance(row):
            raise ValueError(f"missing confirmation, reviewer or review time: {rid}")
        if records.get(rid) != identity:
            raise ValueError(f"batch review refers to a different annotation or result: {rid}")
        prior = existing[rid]
        if (prior["review_status"] != "accepted" or not has_review_provenance(prior)
                or identity != (prior["annotation_id"], prior["result_sha256"])):
            prior.update({field: row[field] for field in DETECTION_FIELDS})

    with args.output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(existing.values())
    return len(submitted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    prepare_parser = modes.add_parser("prepare", help="create an HTML packet for manual review")
    merge_parser = modes.add_parser("merge", help="merge verified batch records into a new full review CSV")
    for mode in (prepare_parser, merge_parser):
        for option in ("image-index", "export", "output"):
            mode.add_argument(f"--{option}", type=Path, required=True)
    prepare_parser.add_argument("--review-ids", type=Path, required=True)
    prepare_parser.add_argument("--notes", type=Path, help="optional JSON object mapping review IDs to notes")
    prepare_parser.add_argument("--port", type=int, default=8080)
    merge_parser.add_argument("--review-log", type=Path, required=True)
    merge_parser.add_argument("--batch-csv", type=Path, required=True)
    args = parser.parse_args()
    try:
        count = prepare(args) if args.mode == "prepare" else merge(args)
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as exc:
        parser.exit(1, f"Review batch failed: {exc}\n")
    print(f"{count} records written to {args.output}")


if __name__ == "__main__":
    main()
