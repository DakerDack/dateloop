"""Real V0 end-to-end VAL evaluation across Cloud Studio's separate YOLO/OCR venvs.

Stage 'detect' runs in .venv-yolo, predicts boxes from original VAL images,
matches them once to A-reviewed boxes at fixed IoU 0.50, saves predicted crops.
Stage 'recognize' runs in .venv-ocr, loads the actual trained PP-OCRv5 model,
recognizes only those predicted crops, and reports E2E raw-text exact recall.
No GT-box crops are passed to OCR. No locked_test file is read or written.
No third-party dependencies are installed. Neither stage admits/deploys a model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

try:
    from .real_backends import UltralyticsDateDetector, PaddleOcrCheckpointRecognizer
    from .reference_pipeline import (crop_xyxy, validate_xyxy, PIPELINE_VERSION,
                                     CROP_PREPROCESS_VERSION, RAW_OCR_POSTPROCESS_VERSION)
except ImportError:
    from real_backends import UltralyticsDateDetector, PaddleOcrCheckpointRecognizer
    from reference_pipeline import (crop_xyxy, validate_xyxy, PIPELINE_VERSION,
                                    CROP_PREPROCESS_VERSION, RAW_OCR_POSTPROCESS_VERSION)

DATASET_RE = re.compile(r"^ds_[0-9A-HJKMNP-TV-Z]{26}$")
SOURCE_COMMIT = "b03f46425e8ff4442b268ce449e3eef758146cd4"
IOU_THRESHOLD = 0.50
DETECT_CONFIDENCE = 0.25
DETECT_IMGSZ = 640


class E2EError(ValueError):
    pass


def sha_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise E2EError("expected JSON object")
    return value


def match_boxes(predicted, reviewed, threshold=IOU_THRESHOLD):
    """One-to-one confidence-ordered IoU matching. No GT boxes are crops."""
    if not isinstance(threshold, (int, float)) or not 0 < threshold <= 1:
        raise E2EError("invalid fixed IoU threshold")
    true_boxes = [validate_xyxy(box) for box in reviewed]
    result = [None] * len(predicted)
    used = set()
    order = sorted(range(len(predicted)),
                   key=lambda i: (-float(predicted[i]["confidence"]), i))
    for index in order:
        candidate = validate_xyxy(predicted[index]["xyxy"])
        def iou(target):
            x1 = max(candidate[0], target[0])
            y1 = max(candidate[1], target[1])
            x2 = min(candidate[2], target[2])
            y2 = min(candidate[3], target[3])
            intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
            a = (candidate[2] - candidate[0]) * (candidate[3] - candidate[1])
            b = (target[2] - target[0]) * (target[3] - target[1])
            return intersection / (a + b - intersection)
        options = [(iou(box), i) for i, box in enumerate(true_boxes) if i not in used]
        if options:
            score, gt_index = max(options, key=lambda z: (z[0], -z[1]))
            if score >= threshold:
                used.add(gt_index)
                result[index] = {"gt_box_index": gt_index, "iou": score}
    return result


def frozen_val_rows(snapshot: Path):
    receipt = read_json(snapshot / "gate1_verified.json")
    dataset_id = receipt.get("dataset_id")
    if (not isinstance(dataset_id, str) or not DATASET_RE.fullmatch(dataset_id)
            or snapshot.name != dataset_id):
        raise E2EError("invalid frozen dataset ID")
    if (receipt.get("status") != "passed"
            or receipt.get("formal_train_allowed") is not True
            or receipt.get("locked_test_image_reads") != 0
            or receipt.get("locked_test_annotation_reads") != 0):
        raise E2EError("B Gate 1 not passed / locked_test isolation broken")
    expected_hash = receipt.get("manifest_sha256", "")
    manifest = snapshot / "manifest.json"
    if expected_hash != "sha256:" + sha_file(manifest):
        raise E2EError("manifest differs from Gate 1 SHA")
    doc = read_json(manifest)
    if doc.get("dataset_id") != dataset_id or not isinstance(doc.get("rows"), list):
        raise E2EError("manifest dataset mismatch")
    rows = [row for row in doc["rows"] if row.get("split") == "val"]
    if len(rows) != receipt.get("val_images") or not rows:
        raise E2EError("formal validation membership count mismatch")
    return receipt, rows


def private_object(snapshot: Path, dataset_id: str, uri: str, prefix: str):
    expected = f"s3://dateloop-data/datasets/{dataset_id}/"
    if not isinstance(uri, str) or not uri.startswith(expected):
        raise E2EError("object URI differs from formal dataset")
    suffix = uri[len(expected):]
    if (not suffix.startswith(prefix) or "//" in suffix or "\\" in suffix
            or any(v in ("", ".", "..") for v in suffix.split("/"))):
        raise E2EError("object path is invalid or outside val")
    path = (snapshot / suffix).resolve()
    if not path.is_relative_to(snapshot) or not path.is_file():
        raise E2EError("required train/val artifact unavailable")
    return path


def reviewed_targets(annotation, sample_id):
    if (annotation.get("sample_id") != sample_id
            or annotation.get("review_status") != "accepted"):
        raise E2EError("annotation is not accepted for the frozen sample")
    boxes = annotation.get("boxes")
    ocr = annotation.get("ocr")
    if not isinstance(boxes, list) or not isinstance(ocr, list) or not boxes:
        raise E2EError("reviewed GT annotation lacks regions/text")
    if len(boxes) != len(ocr):
        raise E2EError("GT box/text count mismatch")
    coords = []
    texts = {}
    for i, box in enumerate(boxes):
        if box.get("label") != "date_region":
            raise E2EError("GT class is not date_region")
        coords.append(validate_xyxy([box[k] for k in ("x1", "y1", "x2", "y2")]))
    for entry in ocr:
        index = entry.get("box_index")
        if type(index) is not int or not 0 <= index < len(boxes) or index in texts:
            raise E2EError("invalid GT transcript association")
        if not isinstance(entry.get("raw_text"), str):
            raise E2EError("GT transcript missing")
        texts[index] = entry["raw_text"]
    if set(texts) != set(range(len(boxes))):
        raise E2EError("GT transcripts incomplete")
    return coords, texts


def completed_metadata(path, dataset_id, manifest_sha):
    info = read_json(path)
    if info.get("status") != "completed" or info.get("dataset_version") != dataset_id:
        raise E2EError("training metadata is not completed for the frozen dataset")
    if info.get("dataset_manifest_sha256", info.get("manifest_sha256")) != manifest_sha:
        raise E2EError("model provenance manifest SHA mismatch")
    return info


def stage_detect(args):
    snapshot = args.snapshot.resolve()
    gate, rows = frozen_val_rows(snapshot)
    dataset_id = gate["dataset_id"]
    out = args.out.resolve()
    if not out.is_relative_to(snapshot.parent.parent):
        raise E2EError("E2E output must remain under private_dateloop")
    if out.exists():
        raise FileExistsError("E2E evaluation directory exists; never overwrite")
    train_meta = completed_metadata(args.yolo_metadata, dataset_id,
                                    gate["manifest_sha256"].removeprefix("sha256:"))
    if train_meta.get("mode") != "train" or train_meta.get("split") != "val":
        raise E2EError("YOLO model must be from formal training")
    if sha_file(args.yolo_weights) != train_meta.get("weights_sha256"):
        raise E2EError("trained YOLO weight SHA mismatch")
    detector = UltralyticsDateDetector(args.yolo_weights, device=args.device,
                                      confidence=DETECT_CONFIDENCE, imgsz=DETECT_IMGSZ)
    out.mkdir(parents=True)
    crops = out / "predicted_crops"
    crops.mkdir()
    evaluated = []
    total_gt = total_matched = total_pred = 0
    for i, row in enumerate(rows):
        img_path = private_object(snapshot, dataset_id, row["image_uri"], "yolo/images/val/")
        ann_path = private_object(snapshot, dataset_id, row["annotation_uri"], "annotations/")
        if sha_file(img_path) != row["image_sha256"].removeprefix("sha256:"):
            raise E2EError("validation image SHA differs from manifest")
        annotation = read_json(ann_path)
        if annotation.get("annotation_sha256") != row["annotation_sha256"]:
            raise E2EError("reviewed annotation SHA differs from manifest")
        gt_boxes, gt_text = reviewed_targets(annotation, row["sample_id"])
        with Image.open(img_path) as source:
            image = source.convert("RGB")
            predictions = detector.detect(image)
            assignments = match_boxes(predictions, gt_boxes)
            items = []
            for j, (box, match) in enumerate(zip(predictions, assignments)):
                crop, xyxy = crop_xyxy(image, box["xyxy"], padding=0)
                relative = f"predicted_crops/crop_{i:04d}_{j:03d}.png"
                crop.save(out / relative)
                item = {
                    "crop": relative, "crop_sha256": sha_file(out / relative),
                    "box_index": j, "xyxy": box["xyxy"], "crop_xyxy": xyxy,
                    "det_confidence": box["confidence"],
                    "gt_box_index": match["gt_box_index"] if match else None,
                    "iou": match["iou"] if match else None,
                    "gt_text": gt_text[match["gt_box_index"]] if match else None,
                }
                items.append(item)
        total_gt += len(gt_boxes)
        total_pred += len(predictions)
        total_matched += sum(x is not None for x in assignments)
        evaluated.append({"sample_id": row["sample_id"], "gt_count": len(gt_boxes),
                          "predictions": items})
    report = {
        "schema_version": "b-real-e2e-val-v1",
        "status": "detector_completed",
        "dataset_id": dataset_id,
        "manifest_sha256": gate["manifest_sha256"],
        "yolo_weights_sha256": "sha256:" + sha_file(args.yolo_weights),
        "yolo_training_metadata_sha256": "sha256:" + sha_file(args.yolo_metadata),
        "val_images": len(rows), "gt_regions": total_gt,
        "predicted_regions": total_pred, "matched_regions": total_matched,
        "iou_threshold": IOU_THRESHOLD, "det_confidence": DETECT_CONFIDENCE,
        "imgsz": DETECT_IMGSZ, "crop_padding": 0,
        "pipeline_version": PIPELINE_VERSION,
        "preprocess_version": CROP_PREPROCESS_VERSION,
        "postprocess_version": RAW_OCR_POSTPROCESS_VERSION,
        "locked_test_object_reads": 0,
        "rows": evaluated,
    }
    (out / "detector_stage.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
    print("REAL E2E VAL DETECTOR STAGE: PASS")


def stage_recognize(args):
    snapshot = args.snapshot.resolve()
    gate, rows = frozen_val_rows(snapshot)
    out = args.out.resolve()
    if not out.is_relative_to(snapshot.parent.parent):
        raise E2EError("E2E output must remain under private_dateloop")
    stage = read_json(out / "detector_stage.json")
    if (stage.get("schema_version") != "b-real-e2e-val-v1"
            or stage.get("status") != "detector_completed"
            or stage.get("dataset_id") != gate["dataset_id"]
            or stage.get("manifest_sha256") != gate["manifest_sha256"]
            or stage.get("val_images") != len(rows)
            or stage.get("locked_test_object_reads") != 0
            or stage.get("iou_threshold") != IOU_THRESHOLD
            or stage.get("det_confidence") != DETECT_CONFIDENCE
            or stage.get("imgsz") != DETECT_IMGSZ
            or stage.get("crop_padding") != 0):
        raise E2EError("detector stage provenance/parameters are invalid")
    if (out / "e2e_val_report.json").exists():
        raise FileExistsError("E2E report already exists; never overwrite")
    ocr_meta = completed_metadata(args.ocr_metadata, gate["dataset_id"],
                                  gate["manifest_sha256"].removeprefix("sha256:"))
    if ocr_meta.get("paddleocr_source_commit") != SOURCE_COMMIT:
        raise E2EError("PaddleOCR source commit mismatch")
    if sha_file(args.ocr_weights) != ocr_meta.get("best_weights_sha256"):
        raise E2EError("trained OCR weight SHA mismatch")
    if sha_file(args.ocr_config) != ocr_meta.get("resolved_config_sha256"):
        raise E2EError("OCR resolved config SHA mismatch")
    source = args.paddleocr_source.resolve()
    commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"],
                                     text=True).strip()
    if commit != SOURCE_COMMIT:
        raise E2EError("PaddleOCR source checkout changed")
    dictionary = args.dictionary
    if dictionary is None:
        # Training resolved_config.yml pins the exact character dictionary.
        import yaml
        config = yaml.safe_load(args.ocr_config.read_text(encoding="utf-8"))
        dictionary_path = config.get("Global", {}).get("character_dict_path")
        if not isinstance(dictionary_path, str) or not dictionary_path:
            raise E2EError("resolved OCR config has no character dictionary")
        dictionary = Path(dictionary_path)
    if not dictionary.is_file():
        raise E2EError("OCR character dictionary unavailable")
    model = PaddleOcrCheckpointRecognizer(
        args.ocr_weights, config=args.ocr_config,
        dictionary=dictionary, paddleocr_source=source, device=args.device
    )
    matched = correct = total_predictions = image_exact = 0
    detailed = []
    for entry in stage["rows"]:
        items = []
        image_ok = True
        for p in entry["predictions"]:
            relative = Path(p["crop"])
            path = (out / relative).resolve()
            if (relative.is_absolute() or path.is_relative_to(out / "predicted_crops") is False
                    or not path.is_file() or sha_file(path) != p["crop_sha256"]):
                raise E2EError("predicted crop is missing/mutated/outside output")
            with Image.open(path) as image:
                text, score = model.recognize(image.convert("RGB"))
            expected = p["gt_text"]
            is_exact = bool(expected is not None and text == expected)
            matched += expected is not None
            correct += is_exact
            total_predictions += 1
            image_ok = image_ok and is_exact
            items.append({"box_index": p["box_index"], "gt_box_index": p["gt_box_index"],
                          "raw_text": text, "ocr_confidence": score, "gt_text": expected,
                          "exact": is_exact})
        image_ok = image_ok and len([p for p in entry["predictions"]
                                    if p["gt_box_index"] is not None]) == entry["gt_count"]
        image_exact += bool(image_ok)
        detailed.append({"sample_id": entry["sample_id"], "exact": bool(image_ok),
                         "predictions": items})
    gt_total = stage["gt_regions"]
    if matched != stage["matched_regions"] or total_predictions != stage["predicted_regions"]:
        raise E2EError("detector/recognizer sample count mismatch")
    report = {
        "schema_version": "b-real-e2e-val-report-v1",
        "status": "completed",
        "eval_split": "val",
        "dataset_id": gate["dataset_id"],
        "manifest_sha256": gate["manifest_sha256"],
        "pipeline_version": PIPELINE_VERSION,
        "yolo_weights_sha256": stage["yolo_weights_sha256"],
        "ocr_weights_sha256": "sha256:" + sha_file(args.ocr_weights),
        "detector_stage_sha256": "sha256:" + sha_file(out / "detector_stage.json"),
        "ocr_training_metadata_sha256": "sha256:" + sha_file(args.ocr_metadata),
        "val_images": len(rows), "gt_regions": gt_total,
        "predicted_regions": total_predictions, "matched_regions": matched,
        "raw_exact_matched_regions": correct,
        "iou_threshold": IOU_THRESHOLD,
        "det_confidence": DETECT_CONFIDENCE,
        "detection_box_recall_at_iou50": matched / gt_total,
        "e2e_raw_text_exact_recall_at_iou50": correct / gt_total,
        "raw_text_accuracy_on_matched_regions": correct / matched if matched else 0.0,
        "fully_correct_images": image_exact,
        "fully_correct_image_rate": image_exact / len(rows),
        "locked_test_object_reads": 0,
        "note": "Matched GT is used ONLY to score YOLO-predicted crops; C owns date parsing.",
        "rows": detailed,
    }
    with (out / "e2e_val_report.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"},
                     ensure_ascii=False, indent=2))
    print("REAL E2E VAL: PASS")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", choices=("detect", "recognize"), required=True)
    p.add_argument("--snapshot", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--device", default="cpu", help="cpu or cuda:0 (explicit)")
    p.add_argument("--yolo-weights", type=Path)
    p.add_argument("--yolo-metadata", type=Path)
    p.add_argument("--ocr-weights", type=Path)
    p.add_argument("--ocr-config", type=Path)
    p.add_argument("--ocr-metadata", type=Path)
    p.add_argument("--dictionary", type=Path)
    p.add_argument("--paddleocr-source", type=Path)
    a = p.parse_args()
    if a.stage == "detect":
        if a.yolo_weights is None or a.yolo_metadata is None:
            p.error("detect requires --yolo-weights and --yolo-metadata")
        stage_detect(a)
    else:
        if any(x is None for x in (a.ocr_weights, a.ocr_config, a.ocr_metadata,
                                   a.paddleocr_source)):
            p.error("recognize requires OCR weights/config/metadata/source")
        stage_recognize(a)


if __name__ == "__main__":
    main()
