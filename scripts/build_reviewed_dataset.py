"""Build the local YOLO and PaddleOCR package from reviewed DateLoop data."""

import argparse
import csv
import hashlib
import io
import json
import re
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

if __package__:
    from .check_review_readiness import check_detection_reviews, detection_records, read_csv, read_exclusions
    from .plan_group_splits import IDENTITY, SCHEMA, SPLITS, locked_hash, reviewed_rows
    from .refresh_ocr_review import crop_bounds, unique_index
    from .stage_dataset_publication import stage_publication
else:
    from check_review_readiness import check_detection_reviews, detection_records, read_csv, read_exclusions
    from plan_group_splits import IDENTITY, SCHEMA, SPLITS, locked_hash, reviewed_rows
    from refresh_ocr_review import crop_bounds, unique_index
    from stage_dataset_publication import stage_publication

OCR_FIELDS = {
    "review_id", "annotation_id", "annotation_region_id", "crop_path", "crop_bounds",
    "crop_sha256", "confirmed_transcription", "review_status",
}
YOLO_CONFIG = "train: images/train\nval: images/val\ntest: images/locked_test\nnames: [date_region]\n"
LOCK_FIELDS = ("sample_id", "group_id", "image_sha256", "annotation_sha256")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, payload):
    data = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    path.write_bytes(data)
    return sha256(data)


def reviewed_plan(path, reviewed, exclusions=None):
    plan = json.loads(path.read_text(encoding="utf-8"))
    if plan["schema_version"] != SCHEMA:
        raise ValueError("expected the reviewed group split plan")
    if plan.get("excluded_images", {}) != (exclusions or {}):
        raise ValueError("reviewed exclusion records differ from the split plan")
    rows = unique_index(plan["rows"], lambda row: row["review_id"])
    if rows.keys() != {row["review_id"] for row in reviewed}:
        raise ValueError("split plan coverage does not match the reviewed registry")
    groups = {}
    for actual in reviewed:
        row = rows[actual["review_id"]]
        split = row["split"]
        if split not in SPLITS or any(row[field] != actual[field] for field in IDENTITY):
            raise ValueError(f"split plan identity changed: {actual['review_id']}")
        if groups.setdefault(row["group_id"], split) != split:
            raise ValueError(f"group crosses splits: {row['group_id']}")
    counts = Counter(row["split"] for row in rows.values())
    if set(counts) != set(SPLITS) or counts != plan["counts"]:
        raise ValueError("split counts are invalid or empty")
    if locked_hash(rows.values()) != plan["locked_test_membership_sha256"]:
        raise ValueError("locked test membership checksum does not match")
    return rows, plan


def approved_crop(row, current_id, expected, geometry, ocr_root):
    text = row["confirmed_transcription"]
    if row["review_status"] != "accepted" or not text.strip() or any(c in text for c in "\r\n\t"):
        raise ValueError("OCR transcription is unreviewed or invalid")
    if row["annotation_id"] != str(current_id) or json.loads(row["crop_bounds"]) != geometry:
        raise ValueError("OCR review refers to different annotation coordinates")
    relative = Path(row["crop_path"])
    if len(relative.parts) != 2 or relative.parts[0] != "ocr_crops" or relative.suffix != ".png":
        raise ValueError("invalid OCR crop path")
    data = (ocr_root / relative).read_bytes()
    digest = sha256(data)
    if digest != row["crop_sha256"]:
        raise ValueError("OCR crop bytes changed")
    with Image.open(io.BytesIO(data)) as actual:
        if actual.format != "PNG" or actual.size != expected.size or actual.convert("RGB").tobytes() != expected.tobytes():
            raise ValueError("OCR crop pixels do not match the reviewed detection region")
    return text, data, digest


def package_image(stage, row, annotation, studio, ocr_rows, ocr_root, *, image_name=None, region_geometry=None):
    rid, split = row["review_id"], row["split"]
    image_name = image_name or f"{rid}.jpg"
    image_path = f"yolo/images/{split}/{image_name}"
    label_path = f"yolo/labels/{split}/{rid}.txt"
    annotation_path = f"annotations/{rid}.json"
    image_bytes = (studio / "images" / image_name).read_bytes()
    if sha256(image_bytes) != row["image_sha256"]:
        raise ValueError(f"image bytes changed: {rid}")
    regions = unique_index(
        (region for region in annotation["result"] if region["type"] == "rectanglelabels"),
        lambda region: region["id"],
    )
    if not regions or regions.keys() != ocr_rows.keys():
        raise ValueError(f"OCR review coverage differs from date regions: {rid}")
    labels, crops = [], []
    with Image.open(io.BytesIO(image_bytes)) as source:
        expected_format = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}[Path(image_name).suffix]
        if source.format != expected_format:
            raise ValueError(f"expected an oriented {expected_format}: {rid}")
        image = source.convert("RGB")
        for region_id, region in sorted(regions.items()):
            try:
                if region_geometry is None:
                    bounds = crop_bounds(region, image.size)
                    crop = image.crop(bounds)
                    x, y, w, h = (region["value"][key] / 100 for key in ("x", "y", "width", "height"))
                    box = [x + w / 2, y + h / 2, w, h]
                    geometry = list(bounds)
                else:
                    projected = region_geometry(region, image.size)
                    crop, geometry, box = projected.crop(image), projected.crop_geometry, projected.yolo_box
                text, data, digest = approved_crop(ocr_rows[region_id], annotation["id"], crop, geometry, ocr_root)
            except (OSError, KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{rid}/{region_id}: {exc}") from exc
            labels.append("0 " + " ".join(format(coord, ".12g") for coord in box))
            name = f"{rid}_{sha256(region_id.encode('utf-8'))[:24]}.png"
            relative = f"ocr/images/{name}"
            with (stage / relative).open("xb") as stream:
                stream.write(data)
            crops.append({
                "region_id": region_id, "box_yolo": box, "crop_bounds": geometry,
                "path": relative, "sha256": digest, "text": text,
            })
    (stage / image_path).write_bytes(image_bytes)
    label_bytes = ("\n".join(labels) + "\n").encode("utf-8")
    (stage / label_path).write_bytes(label_bytes)
    annotation_hash = write_json(stage / annotation_path, {
        "review_id": rid, "label_studio_annotation_id": annotation["id"], "regions": crops,
    })
    return {
        **row, "sample_id": rid, "image_path": image_path, "yolo_label_path": label_path,
        "yolo_label_sha256": sha256(label_bytes), "annotation_path": annotation_path,
        "annotation_sha256": annotation_hash, "ocr_paths": crops,
    }


def build(args):
    if args.output.exists():
        raise FileExistsError(f"choose a new output directory: {args.output}")
    publication_config = getattr(args, "publication_config", None)
    publication_inputs = [getattr(args, name, None) for name in (
        "platform_ids", "contracts_dir", "source_provenance", "previous_formal_locked_list",
    )]
    if (publication_config and not all(publication_inputs[:2])) or (not publication_config and any(publication_inputs)):
        raise ValueError("publication requires a config, platform ID registry and contract schemas")
    previous = None
    if bool(args.previous_locked_list) != bool(args.previous_locked_list_sha256):
        raise ValueError("provide both the previous locked test list and its recorded SHA-256")
    if args.previous_locked_list:
        expected = args.previous_locked_list_sha256.removeprefix("sha256:").lower()
        previous_bytes = args.previous_locked_list.read_bytes()
        if not re.fullmatch(r"[0-9a-f]{64}", expected) or sha256(previous_bytes) != expected:
            raise ValueError("previous locked test list SHA-256 does not match the recorded value")
        previous = json.loads(previous_bytes)
    exclusions = read_exclusions(getattr(args, "excluded_images", None))
    reviewed = reviewed_rows(args.groups, args.label_studio_dir, exclusions)
    splits, plan = reviewed_plan(args.split_plan, reviewed, exclusions)
    groups = {row["review_id"]: row["archive_path"] for row in reviewed}
    ocr = defaultdict(dict)
    for row in read_csv(args.ocr_review, OCR_FIELDS):
        rid, region = row["review_id"], row["annotation_region_id"]
        if rid in exclusions:
            continue
        if rid not in splits or not region or region in ocr[rid]:
            raise ValueError(f"unexpected or duplicate OCR row: {rid}/{region}")
        ocr[rid][region] = row

    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix=".dataset-build-") as temp:
        snapshot = Path(temp) / "export.json"
        export_bytes = args.detection_export.read_bytes()
        snapshot.write_bytes(export_bytes)
        issues = []
        records = detection_records(snapshot, groups, issues, exclusions)
        accepted = check_detection_reviews(args.detection_review, records, groups, issues, exclusions)
        if issues or accepted != len(groups):
            counts = dict(Counter(kind for kind, _ in issues))
            raise ValueError(f"detection review incomplete: {accepted}/{len(groups)} accepted, {counts}")

        stage = Path(temp) / "dataset"
        for split in SPLITS:
            for kind in ("images", "labels"):
                (stage / "yolo" / kind / split).mkdir(parents=True)
        (stage / "ocr" / "images").mkdir(parents=True)
        (stage / "annotations").mkdir()
        tasks = [task for task in json.loads(export_bytes.decode("utf-8-sig"))
                 if task["data"]["review_id"] not in exclusions]
        rows = []
        for task in sorted(tasks, key=lambda task: task["data"]["review_id"]):
            rid = task["data"]["review_id"]
            annotation = next(a for a in task["annotations"] if a.get("was_cancelled") is False)
            rows.append(package_image(stage, splits[rid], annotation, args.label_studio_dir,
                                      ocr[rid], args.ocr_review.parent))

        locked = [{key: row[key] for key in LOCK_FIELDS} for row in rows if row["split"] == "locked_test"]
        if previous is not None:
            if locked != previous["rows"]:
                raise ValueError("locked test members, image hashes or annotation hashes changed")
        lock_name = "locked_test_list_local.json"
        lock_hash = write_json(stage / lock_name, {"id_scope": "local_review_id", "rows": locked})
        (stage / f"{lock_name}.sha256").write_text(f"{lock_hash}  {lock_name}\n", encoding="ascii")
        (stage / "yolo" / "data.yaml").write_text(YOLO_CONFIG, encoding="utf-8")
        for split in SPLITS:
            lines = [f"{crop['path'].removeprefix('ocr/')}\t{crop['text']}"
                     for row in rows if row["split"] == split for crop in row["ocr_paths"]]
            label_list = "\n".join(lines) + "\n"
            (stage / "ocr" / f"{split}.txt").write_text(label_list, encoding="utf-8")
            if split == "locked_test":
                (stage / "ocr" / "test.txt").write_text(label_list, encoding="utf-8")
        manifest = {
            "status": "reviewed_local_pending_shared_validation",
            "dataset_alias": args.dataset_alias,
            "detection_export_sha256": sha256(export_bytes),
            "locked_test_membership_sha256": plan["locked_test_membership_sha256"],
            "locked_test_list_sha256": lock_hash,
            "counts": {
                "total": len(rows), **plan["counts"],
                "ocr_crops_total": sum(len(row["ocr_paths"]) for row in rows),
            },
            "rows": rows,
        }
        if exclusions:
            manifest["excluded_images"] = exclusions
        write_json(stage / "handoff_manifest_local.json", manifest)
        if publication_config:
            stage_publication(stage, manifest, tasks, args)
        (stage / "README.md").write_text(
            f"# {args.dataset_alias}\n\n"
            "Use the absolute path to `yolo/data.yaml` as the YOLO data configuration. "
            "For PaddleOCR use `ocr/` as the image root and the corresponding `train.txt`, "
            "`val.txt` or `test.txt` as the label list. Reserve the test set for independent evaluation.\n\n"
            "`handoff_manifest_local.json` links each image, detection label, annotation and OCR crop. "
            "`locked_test_list_local.json` records the local test membership and content checksums.\n\n"
            "Products-Real entries are from ExpDate, KIST, CC BY 4.0. "
            "Seker and Ahn (2022), Expert Systems with Applications 203, 117310. "
            "https://felizang.github.io/expdate/index_expdate.html\n",
            encoding="utf-8",
        )
        stage.rename(args.output)
    return manifest["counts"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("groups", "label-studio-dir", "split-plan", "detection-export", "detection-review",
                   "ocr-review", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--dataset-alias", required=True)
    parser.add_argument("--excluded-images", type=Path, help="Same reviewed exclusion CSV as the split plan")
    parser.add_argument("--previous-locked-list", type=Path)
    parser.add_argument("--previous-locked-list-sha256", help="SHA-256 saved when the prior list was frozen")
    for option in ("publication-config", "platform-ids", "contracts-dir", "source-provenance",
                   "previous-formal-locked-list"):
        parser.add_argument(f"--{option}", type=Path)
    args = parser.parse_args()
    try:
        counts = build(args)
    except (OSError, ValueError, KeyError, TypeError, ImportError, csv.Error) as exc:
        parser.exit(1, f"Dataset build failed: {exc}\n")
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
