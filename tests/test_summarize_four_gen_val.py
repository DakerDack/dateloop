"""Synthetic-only regression tests for four-generation frozen VAL aggregation."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "model_evolution"))
from summarize_four_gen_val import build, write_outputs, AnalysisError


def save_run(root, version, outcome, sample_id="private-sample", split="val"):
    directory = root / version
    directory.mkdir()
    target = "PRIVATE-OCR-TEXT"
    is_matched = outcome != "unmatched"
    is_exact = outcome == "exact"
    prediction = ({
        "box_index": 0, "gt_box_index": 0, "gt_text": target,
        "iou": 0.9, "det_confidence": 0.9, "crop_xyxy": [0, 0, 20, 20],
    } if is_matched else None)
    stage = {
        "schema_version": "b-real-e2e-val-v1", "status": "detector_completed",
        "dataset_id": "ds_frozen_val", "manifest_sha256": "sha256:manifest",
        "pipeline_version": "pipeline-v1",
        "preprocess_version": "crop-v1", "postprocess_version": "raw-v1",
        "yolo_weights_sha256": "sha256:" + version,
        "val_images": 1, "gt_regions": 1,
        "predicted_regions": int(is_matched), "matched_regions": int(is_matched),
        "iou_threshold": 0.5, "det_confidence": 0.25, "imgsz": 640,
        "crop_padding": 0, "locked_test_object_reads": 0,
        "rows": [{"sample_id": sample_id, "gt_count": 1,
                  "predictions": [prediction] if prediction else []}],
    }
    stage_path = directory / "detector_stage.json"
    stage_path.write_text(json.dumps(stage), encoding="utf-8")
    digest = hashlib.sha256(stage_path.read_bytes()).hexdigest()
    report_preds = ([{
        "box_index": 0, "gt_box_index": 0, "gt_text": target,
        "raw_text": target if is_exact else "MISMATCH",
        "exact": is_exact,
    }] if is_matched else [])
    report = {
        "schema_version": "b-real-e2e-val-report-v1", "status": "completed",
        "eval_split": split, "dataset_id": "ds_frozen_val",
        "manifest_sha256": "sha256:manifest",
        "pipeline_version": "pipeline-v1",
        "yolo_weights_sha256": "sha256:" + version,
        "ocr_weights_sha256": "sha256:ocr-" + version,
        "detector_stage_sha256": "sha256:" + digest,
        "val_images": 1, "gt_regions": 1,
        "predicted_regions": int(is_matched), "matched_regions": int(is_matched),
        "raw_exact_matched_regions": int(is_exact),
        "iou_threshold": 0.5, "fully_correct_images": int(is_exact),
        "detection_box_recall_at_iou50": float(is_matched),
        "e2e_raw_text_exact_recall_at_iou50": float(is_exact),
        "fully_correct_image_rate": float(is_exact),
        "locked_test_object_reads": 0,
        "rows": [{"sample_id": sample_id, "exact": is_exact,
                  "predictions": report_preds}],
    }
    report_path = directory / "e2e_val_report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    return report_path


def four(tmp_path):
    private = tmp_path / "private"
    private.mkdir()
    reports = {
        "V0": save_run(private, "V0", "mismatch"),
        "V1": save_run(private, "V1", "exact"),
        "V2": save_run(private, "V2", "unmatched"),
        "V3": save_run(private, "V3", "exact"),
    }
    return private, reports


def test_counts_and_paired_regressions(tmp_path):
    root, files = four(tmp_path)
    result = build(files, root)
    assert result["eval_split"] == "val"
    assert result["runs"]["V0"]["metrics"]["matched_gt_but_text_mismatch"] == 1
    assert result["runs"]["V2"]["metrics"]["unmatched_gt_at_iou_threshold"] == 1
    assert result["consecutive_deltas"]["V0_to_V1"]["improved_gt_regions"] == 1
    assert result["consecutive_deltas"]["V1_to_V2"]["regressed_gt_regions"] == 1
    assert result["consecutive_deltas"]["V2_to_V3"]["improved_gt_regions"] == 1
    output = root / "summary"
    write_outputs(result, output)
    text = (output / "four_generation_error_summary.json").read_text()
    assert "PRIVATE-OCR-TEXT" not in text and "private-sample" not in text
    assert len((output / "four_generation_error_counts.csv").read_text().splitlines()) == 5
    with pytest.raises(AnalysisError, match="already exists"):
        write_outputs(result, output)


def test_reject_locked_test_even_if_named_val(tmp_path):
    root, files = four(tmp_path)
    path = files["V2"]
    report = json.loads(path.read_text())
    report["eval_split"] = "locked_test"
    path.write_text(json.dumps(report))
    with pytest.raises(AnalysisError, match="non-VAL"):
        build(files, root)


def test_reject_mismatched_stage_hash(tmp_path):
    root, files = four(tmp_path)
    path = files["V0"]
    report = json.loads(path.read_text())
    report["detector_stage_sha256"] = "sha256:" + "0" * 64
    path.write_text(json.dumps(report))
    with pytest.raises(AnalysisError, match="SHA"):
        build(files, root)


def test_reject_cross_generation_sample_mismatch(tmp_path):
    root = tmp_path / "private"
    root.mkdir()
    files = {
        v: save_run(root, v, "exact", sample_id="wrong" if v == "V3" else "same")
        for v in ("V0", "V1", "V2", "V3")
    }
    with pytest.raises(AnalysisError, match="membership"):
        build(files, root)


def test_reject_cross_generation_protocol_mismatch(tmp_path):
    root, files = four(tmp_path)
    stage_path = files["V2"].with_name("detector_stage.json")
    stage = json.loads(stage_path.read_text())
    stage["imgsz"] = 320
    stage_path.write_text(json.dumps(stage))
    report = json.loads(files["V2"].read_text())
    report["detector_stage_sha256"] = "sha256:" + hashlib.sha256(stage_path.read_bytes()).hexdigest()
    files["V2"].write_text(json.dumps(report))
    with pytest.raises(AnalysisError, match="protocol differs"):
        build(files, root)


def test_reject_file_outside_private_root(tmp_path):
    root, files = four(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    files["V3"] = save_run(outside, "V3", "exact")
    with pytest.raises(AnalysisError, match="inside private root"):
        build(files, root)
