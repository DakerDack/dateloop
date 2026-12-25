"""All test inputs are synthetic; no private datasets, models, or locked_test."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "model_evolution"))
from build_course_ledger import build


def make_case(tmp_path):
    index = {"schema_version": "dateloop-course-ledger-input-v1", "rounds": []}
    frozen_eval = "ds_test_frozen_val"
    values = [4, 7, 6, 5]
    for i, version in enumerate(("V0", "V1", "V2", "V3")):
        directory = tmp_path / version
        directory.mkdir()
        train_id = "ds_training_" + version
        manifest = directory / "manifest.json"
        manifest.write_text(json.dumps({"dataset_id": train_id}))
        manifest_sha = hashlib.sha256(manifest.read_bytes()).hexdigest()
        yolo_sha = f"{i+1:064x}"
        ocr_sha = f"{i+6:064x}"
        yolo = {
            "status": "completed", "mode": "train", "split": "val",
            "dataset_version": train_id, "dataset_manifest_sha256": manifest_sha,
            "config_sha256": f"{i+10:064x}", "weights_sha256": yolo_sha,
            "git_commit": f"{i+1:040x}",
            "metrics": {"map50": 0.9, "map50_95": 0.7},
        }
        ocr = {
            "status": "completed", "dataset_version": train_id,
            "manifest_sha256": manifest_sha, "best_weights_sha256": ocr_sha,
            "git_commit": f"{i+1:040x}", "config_sha256": f"{i+20:064x}",
        }
        report = {
            "schema_version": "b-real-e2e-val-report-v1",
            "status": "completed", "eval_split": "val",
            "locked_test_object_reads": 0, "dataset_id": frozen_eval,
            "manifest_sha256": "sha256:frozen-val", "pipeline_version": "fixed",
            "yolo_weights_sha256": "sha256:" + yolo_sha,
            "ocr_weights_sha256": "sha256:" + ocr_sha,
            "val_images": 10, "gt_regions": 10, "matched_regions": 8,
            "raw_exact_matched_regions": values[i], "fully_correct_images": values[i],
            "predicted_regions": 9, "iou_threshold": 0.5,
            "det_confidence": 0.25,
            "e2e_raw_text_exact_recall_at_iou50": values[i] / 10,
        }
        for name, document in (("yolo.json", yolo), ("ocr.json", ocr),
                               ("e2e.json", report)):
            (directory / name).write_text(json.dumps(document))
        index["rounds"].append({
            "round": version, "dataset_id": train_id,
            "parent_dataset_id": "ds_training_" + ("V0", "V1", "V2")[i-1] if i else None,
            "train_manifest": str(manifest),
            "yolo_metadata": str(directory / "yolo.json"),
            "ocr_metadata": str(directory / "ocr.json"),
            "e2e_val_report": str(directory / "e2e.json"),
            "new_images": 0 if i == 0 else 4,
            "new_regions": 0 if i == 0 else 5,
        })
    return index


def test_verified_ledger_selects_v1(tmp_path):
    index = make_case(tmp_path)
    obj = build(index, tmp_path)
    assert obj["selected_val_best"] == "V1"
    assert obj["rounds"]["V2"]["new_images_operator_claim"] == 4
    assert obj["rounds"]["V1"]["e2e_raw_exact_rate"] == 0.7
    assert obj["locked_test_object_reads"] == 0


def test_refuses_fake_model_sha(tmp_path):
    index = make_case(tmp_path)
    source = Path(index["rounds"][1]["e2e_val_report"])
    val = json.loads(source.read_text())
    val["yolo_weights_sha256"] = "sha256:" + "f" * 64
    source.write_text(json.dumps(val))
    with pytest.raises(ValueError, match="weight"):
        build(index, tmp_path)


def test_refuses_locked_test_report(tmp_path):
    index = make_case(tmp_path)
    source = Path(index["rounds"][2]["e2e_val_report"])
    val = json.loads(source.read_text())
    val["eval_split"] = "locked_test"
    source.write_text(json.dumps(val))
    with pytest.raises(ValueError, match="VAL-only"):
        build(index, tmp_path)


def test_refuses_different_common_val(tmp_path):
    index = make_case(tmp_path)
    source = Path(index["rounds"][3]["e2e_val_report"])
    val = json.loads(source.read_text())
    val["dataset_id"] = "ds_other_val"
    source.write_text(json.dumps(val))
    with pytest.raises(ValueError, match="cross-round"):
        build(index, tmp_path)


def test_refuses_broken_parent(tmp_path):
    index = make_case(tmp_path)
    index["rounds"][2]["parent_dataset_id"] = "ds_wrong"
    with pytest.raises(ValueError, match="ancestry"):
        build(index, tmp_path)


def test_refuses_untrusted_external_path(tmp_path):
    index = make_case(tmp_path)
    other = tmp_path.parent / "external_private_document.txt"
    other.write_text("{}")
    index["rounds"][0]["yolo_metadata"] = str(other)
    with pytest.raises(ValueError, match="private"):
        build(index, tmp_path)
