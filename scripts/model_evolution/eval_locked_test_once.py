"""One-shot, authorization-gated locked_test YOLO -> predicted crop -> PaddleOCR E2E.

No locked_test object is opened during preflight. No download or test-object
access is implemented here: A must stage a separately authorized private snapshot.
Run detect in the YOLO venv, then recognize in the PaddleOCR venv. Failure consumes
the one-time claim; never automatically retry or reuse locked_test for tuning.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
from pathlib import Path

from PIL import Image

try:
    from .eval_real_v0_two_venvs import (
        sha_file, match_boxes, reviewed_targets, E2EError,
        IOU_THRESHOLD, DETECT_CONFIDENCE, DETECT_IMGSZ, SOURCE_COMMIT,
    )
    from .real_backends import UltralyticsDateDetector, PaddleOcrCheckpointRecognizer
    from .reference_pipeline import (crop_xyxy, PIPELINE_VERSION,
        CROP_PREPROCESS_VERSION, RAW_OCR_POSTPROCESS_VERSION)
except ImportError:
    from eval_real_v0_two_venvs import (
        sha_file, match_boxes, reviewed_targets, E2EError,
        IOU_THRESHOLD, DETECT_CONFIDENCE, DETECT_IMGSZ, SOURCE_COMMIT,
    )
    from real_backends import UltralyticsDateDetector, PaddleOcrCheckpointRecognizer
    from reference_pipeline import (crop_xyxy, PIPELINE_VERSION,
        CROP_PREPROCESS_VERSION, RAW_OCR_POSTPROCESS_VERSION)

# Values independently verified from A's frozen V0 handoff and B's V1 metadata.
DATASET_ID = "ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8"
MANIFEST_SHA = "0c164ca989a7ea437145dc7833d64154545c4d8b89d375c38cf81c4472b52602"
LOCK_LIST_SHA = "0d1eb050b299376e565fe8a93140dbe8ade01453708119fe001e598778168189"
TRAIN_ID = "v1-offline-r01-active-from-ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8"
TRAIN_SHA = "2176dd69249a43150e753008b4a1ec00a23fabffd41e504e533e6f5ef24ffa2e"
YOLO_SHA = "d2251653d5b1350e708c6316af3166045b16ca7d4dc5978f0b2c5145c060a9f9"
OCR_SHA = "7b84aecb00654070ef1f072d24f1434b10ed83d1e20e036b3db004efab70badc"
OCR_CFG_SHA = "9364b3f300b64368631009ce848e839089125ca6aa3430fbb716672e34ed507f"
YOLO_META_SHA = "eeeb6012bb03e4afed9b73cc44e897193a2765da5d661989fd6371f73b262833"
OCR_META_SHA = "4111410215524af2fed4e352215f41735dc8ba9c739d31949dfd1224ea6aef19"
IMAGE_COUNT = GROUP_COUNT = 177
GT_REGION_COUNT = 195
PRIVATE_ROOT = Path("/workspace/private_dateloop")
AUTH_SCHEMA = "dateloop-final-test-once-approval-v1"
STATE_SCHEMA = "dateloop-final-test-once-audit-v1"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_dict(path: Path) -> dict:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise E2EError("expected JSON object")
    return obj


def private_path(path: Path, prefix: Path) -> Path:
    path, prefix = path.resolve(), prefix.resolve()
    if not path.is_relative_to(prefix) or path == prefix:
        raise E2EError("private final-test path outside controlled area")
    return path


def auth_fields() -> dict:
    return {
        "schema_version": AUTH_SCHEMA,
        "status": "approved",
        "authorized_by": "RyeYen",
        "scope": "one_locked_test_e2e_run",
        "dataset_id": DATASET_ID,
        "manifest_sha256": MANIFEST_SHA,
        "locked_test_list_sha256": LOCK_LIST_SHA,
        "yolo_weights_sha256": YOLO_SHA,
        "ocr_weights_sha256": OCR_SHA,
        "ocr_config_sha256": OCR_CFG_SHA,
        "yolo_metadata_sha256": YOLO_META_SHA,
        "ocr_metadata_sha256": OCR_META_SHA,
        "runner_sha256": sha_file(Path(__file__)),
        "expected_images": IMAGE_COUNT,
        "expected_groups": GROUP_COUNT,
        "expected_regions": GT_REGION_COUNT,
        "iou_threshold": IOU_THRESHOLD,
        "det_confidence": DETECT_CONFIDENCE,
        "imgsz": DETECT_IMGSZ,
        "crop_padding": 0,
        "pipeline_version": PIPELINE_VERSION,
    }


def validated_approval(path: Path, independent_hash: str) -> dict:
    if len(independent_hash) != 64 or not all(c in "0123456789abcdef" for c in independent_hash):
        raise E2EError("an independently supplied approval SHA-256 is mandatory")
    if sha_file(path) != independent_hash:
        raise E2EError("A approval SHA-256 mismatch")
    obj = read_dict(path)
    expected = auth_fields()
    if obj != expected:
        raise E2EError("A authorization scope/immutable candidate/runner mismatch")
    return obj


def frozen_test_rows(snapshot: Path) -> list[dict]:
    if sha_file(snapshot / "manifest.json") != MANIFEST_SHA:
        raise E2EError("frozen dataset manifest SHA mismatch")
    if sha_file(snapshot / "locked_test_list.json") != LOCK_LIST_SHA:
        raise E2EError("frozen locked_test membership SHA mismatch")
    manifest = read_dict(snapshot / "manifest.json")
    membership = read_dict(snapshot / "locked_test_list.json")
    if manifest.get("dataset_id") != DATASET_ID or membership.get("dataset_id") != DATASET_ID:
        raise E2EError("frozen dataset identity mismatch")
    all_rows = manifest.get("rows")
    listed = membership.get("rows")
    if not isinstance(all_rows, list) or not isinstance(listed, list):
        raise E2EError("frozen membership list missing")
    test_rows = [r for r in all_rows if r.get("split") == "locked_test"]
    groups = {r.get("group_id") for r in test_rows}
    if (len(test_rows) != IMAGE_COUNT or len(listed) != IMAGE_COUNT
            or len(groups) != GROUP_COUNT or None in groups):
        raise E2EError("frozen image/group count mismatch")
    fields = ("sample_id", "group_id", "image_sha256", "annotation_sha256")
    expected = {r.get("sample_id"): tuple(r.get(k) for k in fields) for r in test_rows}
    actual = {r.get("sample_id"): tuple(r.get(k) for k in fields) for r in listed}
    if (len(expected) != IMAGE_COUNT or len(actual) != IMAGE_COUNT
            or any(None in value for value in expected.values()) or expected != actual):
        raise E2EError("frozen membership differs from manifest")
    other_groups = {r.get("group_id") for r in all_rows if r.get("split") != "locked_test"}
    if groups & other_groups:
        raise E2EError("cross-split group leakage")
    return test_rows


def check_file(path: Path, sha: str, role: str) -> None:
    if not path.is_file() or sha_file(path) != sha:
        raise E2EError(role + " SHA-256 mismatch")


def preflight(args) -> tuple[Path, Path, list[dict], str]:
    private = PRIVATE_ROOT.resolve()
    snapshot = private_path(args.snapshot, private / "final_locked_test")
    output = private_path(args.out, private / "evaluations")
    private_path(args.approval, private / "final_test_authorizations")
    validated_approval(args.approval, args.expected_approval_sha256)
    rows = frozen_test_rows(snapshot)  # METADATA ONLY, no image/GT object reads
    for path, expected, role in (
        (args.yolo_weights, YOLO_SHA, "V1 YOLO weights"),
        (args.yolo_metadata, YOLO_META_SHA, "V1 YOLO metadata"),
        (args.ocr_weights, OCR_SHA, "V1 OCR weights"),
        (args.ocr_metadata, OCR_META_SHA, "V1 OCR metadata"),
        (args.ocr_config, OCR_CFG_SHA, "V1 OCR config"),
    ):
        check_file(path, expected, role)
    yolo_meta = read_dict(args.yolo_metadata)
    ocr_meta = read_dict(args.ocr_metadata)
    if (yolo_meta.get("status") != "completed" or ocr_meta.get("status") != "completed"
            or yolo_meta.get("dataset_version") != TRAIN_ID
            or ocr_meta.get("dataset_version") != TRAIN_ID
            or yolo_meta.get("dataset_manifest_sha256") != TRAIN_SHA
            or ocr_meta.get("manifest_sha256") != TRAIN_SHA
            or yolo_meta.get("weights_sha256") != YOLO_SHA
            or ocr_meta.get("best_weights_sha256") != OCR_SHA
            or ocr_meta.get("resolved_config_sha256") != OCR_CFG_SHA
            or ocr_meta.get("paddleocr_source_commit") != SOURCE_COMMIT):
        raise E2EError("V1 Active training provenance mismatch")
    if not args.paddleocr_source.is_dir():
        raise E2EError("PaddleOCR source missing")
    commit = subprocess.check_output(
        ["git", "-C", str(args.paddleocr_source), "rev-parse", "HEAD"], text=True
    ).strip()
    if commit != SOURCE_COMMIT:
        raise E2EError("PaddleOCR source commit mismatch")
    state_file = private / "final_test_state" / "locked_test_once.json"
    if args.stage == "preflight" and state_file.exists():
        raise E2EError("one-time final test was already claimed")
    return snapshot, output, rows, args.expected_approval_sha256


def save_state(path: Path, state: dict, *, create: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if create:
        with path.open("x", encoding="utf-8") as f:
            json.dump(state, f, indent=2, sort_keys=True)
            f.write("\n")
    else:
        temp = path.with_suffix(".tmp")
        with temp.open("x", encoding="utf-8") as f:
            json.dump(state, f, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(temp, path)


def stage_claim(args, output: Path, approval_sha: str) -> tuple[Path, dict]:
    path = PRIVATE_ROOT.resolve() / "final_test_state/locked_test_once.json"
    state = {
        "schema_version": STATE_SCHEMA, "status": "detect_running",
        "dataset_id": DATASET_ID, "approval_sha256": approval_sha,
        "runner_sha256": sha_file(Path(__file__)),
        "out": str(output), "image_object_reads": 0, "annotation_object_reads": 0,
    }
    save_state(path, state, create=True)  # permanent, unique claim before any test-object read
    return path, state


def count_read(state_path: Path, state: dict, kind: str) -> None:
    name = kind + "_object_reads"
    state[name] += 1  # counts attempted reads, even if an open/read fails
    save_state(state_path, state)


def object_path(snapshot: Path, uri: str, required_prefix: str) -> Path:
    base = f"s3://dateloop-data/datasets/{DATASET_ID}/"
    if not isinstance(uri, str) or not uri.startswith(base + required_prefix):
        raise E2EError("frozen test object URI/prefix mismatch")
    relative = uri[len(base):]
    if "\\" in relative or any(p in ("", ".", "..") for p in relative.split("/")):
        raise E2EError("unsafe locked_test object path")
    path = (snapshot / relative).resolve()
    if not path.is_relative_to(snapshot) or not path.is_file():
        raise E2EError("authorized test object unavailable")
    return path


def read_object(path: Path, state_path: Path, state: dict, kind: str, limit: int) -> bytes:
    count_read(state_path, state, kind)
    if path.stat().st_size > limit:
        raise E2EError("locked_test object exceeds limit")
    return path.read_bytes()


def stage_detect(args, snapshot: Path, out: Path, rows: list, approval_sha: str) -> None:
    if out.exists():
        raise FileExistsError("final test output exists")
    state_path, state = stage_claim(args, out, approval_sha)
    try:
        out.mkdir(parents=True, exist_ok=False)
        (out / "predicted_crops").mkdir()
        detector = UltralyticsDateDetector(args.yolo_weights, device="cpu",
            confidence=DETECT_CONFIDENCE, imgsz=DETECT_IMGSZ)
        records = []
        regions = predicted = matched = 0
        for index, row in enumerate(rows):
            image_path = object_path(snapshot, row["image_uri"], "yolo/images/locked_test/")
            annot_path = object_path(snapshot, row["annotation_uri"], "annotations/")
            image_bytes = read_object(image_path, state_path, state, "image", 50_000_000)
            if digest(image_bytes) != row["image_sha256"].removeprefix("sha256:"):
                raise E2EError("locked_test image SHA mismatch")
            ann_bytes = read_object(annot_path, state_path, state, "annotation", 10_000_000)
            ann = json.loads(ann_bytes)
            canonical = {k: ann.get(k) for k in ("sample_id", "boxes", "ocr", "label_config_version")}
            canonical_bytes = json.dumps(canonical, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False).encode("utf-8")
            if (ann.get("annotation_id") != row.get("annotation_id")
                    or ann.get("annotation_sha256") != row["annotation_sha256"]
                    or digest(canonical_bytes) != row["annotation_sha256"].removeprefix("sha256:")):
                raise E2EError("locked_test canonical annotation SHA mismatch")
            gt_boxes, gt_text = reviewed_targets(ann, row["sample_id"])
            with Image.open(io.BytesIO(image_bytes)) as src:
                rgb = src.convert("RGB")
            detections = detector.detect(rgb)
            assignments = match_boxes(detections, gt_boxes, IOU_THRESHOLD)
            entries = []
            for j, (prediction, assignment) in enumerate(zip(detections, assignments)):
                crop, box = crop_xyxy(rgb, prediction["xyxy"], padding=0)
                rel = f"predicted_crops/crop_{index:04d}_{j:03d}.png"
                crop.save(out / rel)
                entries.append({
                    "crop": rel, "crop_sha256": sha_file(out / rel),
                    "box_index": j, "xyxy": prediction["xyxy"],
                    "crop_xyxy": box, "det_confidence": prediction["confidence"],
                    "gt_box_index": assignment["gt_box_index"] if assignment else None,
                    "iou": assignment["iou"] if assignment else None,
                    "gt_text": gt_text[assignment["gt_box_index"]] if assignment else None,
                })
            regions += len(gt_boxes)
            predicted += len(detections)
            matched += sum(x is not None for x in assignments)
            records.append({"sample_id": row["sample_id"], "gt_count": len(gt_boxes),
                "predictions": entries})
        if regions != GT_REGION_COUNT:
            raise E2EError("locked_test GT count does not match frozen A count")
        report = {
            "schema_version": "dateloop-locked-test-detector-v1", "status": "detector_completed",
            "eval_split": "locked_test", "dataset_id": DATASET_ID,
            "manifest_sha256": MANIFEST_SHA, "approval_sha256": approval_sha,
            "yolo_weights_sha256": YOLO_SHA, "runner_sha256": state["runner_sha256"],
            "test_images": len(rows), "gt_regions": regions,
            "predicted_regions": predicted, "matched_regions": matched,
            "iou_threshold": IOU_THRESHOLD, "det_confidence": DETECT_CONFIDENCE,
            "imgsz": DETECT_IMGSZ, "crop_padding": 0,
            "pipeline_version": PIPELINE_VERSION,
            "preprocess_version": CROP_PREPROCESS_VERSION,
            "postprocess_version": RAW_OCR_POSTPROCESS_VERSION,
            "rows": records,
        }
        with (out / "detector_stage.json").open("x", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
        state["detector_stage_sha256"] = sha_file(out / "detector_stage.json")
        state["status"] = "detector_completed"
        save_state(state_path, state)
        print("LOCKED TEST DETECTOR: PASS (authorized one-time run)")
    except BaseException:
        state["status"] = "failed"
        save_state(state_path, state)
        raise


def stage_recognize(args, out: Path, approval_sha: str) -> None:
    state_path = PRIVATE_ROOT.resolve() / "final_test_state/locked_test_once.json"
    state = read_dict(state_path)
    if (state.get("status") != "detector_completed"
            or state.get("out") != str(out)
            or state.get("approval_sha256") != approval_sha
            or state.get("runner_sha256") != sha_file(Path(__file__))):
        raise E2EError("no valid one-time detector claim; resume/retry forbidden")
    detector_file = out / "detector_stage.json"
    if sha_file(detector_file) != state.get("detector_stage_sha256"):
        raise E2EError("detector stage mutated")
    doc = read_dict(detector_file)
    if (doc.get("status") != "detector_completed"
            or doc.get("eval_split") != "locked_test"
            or doc.get("test_images") != IMAGE_COUNT
            or doc.get("gt_regions") != GT_REGION_COUNT
            or doc.get("iou_threshold") != IOU_THRESHOLD
            or doc.get("det_confidence") != DETECT_CONFIDENCE
            or doc.get("imgsz") != DETECT_IMGSZ
            or doc.get("crop_padding") != 0
            or doc.get("pipeline_version") != PIPELINE_VERSION
            or doc.get("yolo_weights_sha256") != YOLO_SHA):
        raise E2EError("detector stage protocol mismatch")
    if (out / "e2e_locked_test_report.json").exists():
        raise FileExistsError("final test report exists; never overwrite")
    state["status"] = "recognize_running"
    save_state(state_path, state)
    try:
        import yaml
        cfg = yaml.safe_load(args.ocr_config.read_text(encoding="utf-8"))
        dictionary = Path(cfg["Global"]["character_dict_path"])
        ocr = PaddleOcrCheckpointRecognizer(args.ocr_weights, config=args.ocr_config,
            dictionary=dictionary, paddleocr_source=args.paddleocr_source, device="cuda:0")
        matched = correct = predictions = correct_images = 0
        results = []
        for sample in doc["rows"]:
            image_correct = True
            entries = []
            for pred in sample["predictions"]:
                rel = Path(pred["crop"])
                path = (out / rel).resolve()
                if (rel.is_absolute() or not path.is_relative_to(out / "predicted_crops")
                        or not path.is_file() or sha_file(path) != pred["crop_sha256"]):
                    raise E2EError("predicted crop altered/missing")
                with Image.open(path) as crop:
                    text, confidence = ocr.recognize(crop.convert("RGB"))
                gt = pred["gt_text"]
                exact = gt is not None and text == gt
                matched += gt is not None
                correct += exact
                predictions += 1
                image_correct = image_correct and exact
                entries.append({"box_index": pred["box_index"],
                    "gt_box_index": pred["gt_box_index"], "raw_text": text,
                    "ocr_confidence": confidence, "gt_text": gt, "exact": exact})
            image_correct = image_correct and sum(
                pred["gt_box_index"] is not None for pred in sample["predictions"]
            ) == sample["gt_count"]
            correct_images += bool(image_correct)
            results.append({"sample_id": sample["sample_id"],
                "exact": bool(image_correct), "predictions": entries})
        if (matched != doc["matched_regions"] or predictions != doc["predicted_regions"]
                or len(results) != IMAGE_COUNT):
            raise E2EError("detector/recognizer count mismatch")
        report = {
            "schema_version": "dateloop-locked-test-e2e-v1", "status": "completed",
            "eval_split": "locked_test", "dataset_id": DATASET_ID,
            "manifest_sha256": MANIFEST_SHA, "locked_test_list_sha256": LOCK_LIST_SHA,
            "approval_sha256": approval_sha, "runner_sha256": state["runner_sha256"],
            "yolo_weights_sha256": YOLO_SHA, "ocr_weights_sha256": OCR_SHA,
            "detector_stage_sha256": state["detector_stage_sha256"],
            "pipeline_version": PIPELINE_VERSION, "test_images": len(results),
            "gt_regions": GT_REGION_COUNT, "matched_regions": matched,
            "predicted_regions": predictions, "raw_exact_matched_regions": correct,
            "iou_threshold": IOU_THRESHOLD, "det_confidence": DETECT_CONFIDENCE,
            "imgsz": DETECT_IMGSZ, "crop_padding": 0,
            "e2e_raw_text_exact_recall_at_iou50": correct / GT_REGION_COUNT,
            "fully_correct_images": correct_images,
            "fully_correct_image_rate": correct_images / len(results),
            "image_object_reads": state["image_object_reads"],
            "annotation_object_reads": state["annotation_object_reads"],
            "note": "GT only scores predicted-box crops. No date-parsing score.",
            "rows": results,
        }
        with (out / "e2e_locked_test_report.json").open("x", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
        state["status"] = "completed"
        state["report_sha256"] = sha_file(out / "e2e_locked_test_report.json")
        save_state(state_path, state)
        print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
        print("LOCKED TEST E2E: PASS")
    except BaseException:
        state["status"] = "failed"
        save_state(state_path, state)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("preflight", "detect", "recognize"), required=True)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--approval", required=True, type=Path)
    parser.add_argument("--expected-approval-sha256", required=True)
    parser.add_argument("--yolo-weights", required=True, type=Path)
    parser.add_argument("--yolo-metadata", required=True, type=Path)
    parser.add_argument("--ocr-weights", required=True, type=Path)
    parser.add_argument("--ocr-metadata", required=True, type=Path)
    parser.add_argument("--ocr-config", required=True, type=Path)
    parser.add_argument("--paddleocr-source", required=True, type=Path)
    args = parser.parse_args(argv)
    snapshot, out, rows, approval_hash = preflight(args)
    if args.stage == "preflight":
        print("LOCKED TEST METADATA/PERMISSION PREFLIGHT: PASS (0 test objects read)")
    elif args.stage == "detect":
        stage_detect(args, snapshot, out, rows, approval_hash)
    else:
        stage_recognize(args, out, approval_hash)


if __name__ == "__main__":
    main()