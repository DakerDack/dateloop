"""Synthetic tests for two-venv REAL-model evaluation orchestrator.

Uses fake model classes only in tests, never reports synthetic scores as real.
"""
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.model_evolution import eval_real_v0_two_venvs as e2e

DS = "ds_" + "A" * 26


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_fixture(tmp_path):
    private = tmp_path / "private_dateloop"
    snap = private / "v0_gate1" / DS
    img_path = snap / "yolo/images/val/date_test.png"
    img_path.parent.mkdir(parents=True)
    Image.new("RGB", (60, 60), (255, 255, 255)).save(img_path)
    ann_path = snap / "annotations/ann_A.json"
    ann = {
        "sample_id": "smp_fake", "annotation_sha256": "sha256:" + "a" * 64,
        "review_status": "accepted",
        "boxes": [{"x1": 10, "y1": 10, "x2": 30, "y2": 30, "label": "date_region"}],
        "ocr": [{"box_index": 0, "raw_text": "2026/11/22"}],
    }
    write_json(ann_path, ann)
    prefix = f"s3://dateloop-data/datasets/{DS}/"
    manifest = {
        "dataset_id": DS, "rows": [
            {"sample_id": "smp_fake", "split": "val",
             "image_uri": prefix + "yolo/images/val/date_test.png",
             "annotation_uri": prefix + "annotations/ann_A.json",
             "image_sha256": "sha256:" + digest(img_path),
             "annotation_sha256": ann["annotation_sha256"]},
            # locked_test has metadata ONLY: its actual image MUST NOT be present.
            {"sample_id": "smp_locked", "split": "locked_test",
             "image_uri": prefix + "yolo/images/locked_test/forbidden.png",
             "annotation_uri": prefix + "annotations/ann_secret.json"},
        ],
    }
    write_json(snap / "manifest.json", manifest)
    gate = {
        "status": "passed", "formal_train_allowed": True, "dataset_id": DS,
        "manifest_sha256": "sha256:" + digest(snap / "manifest.json"),
        "val_images": 1, "locked_test_image_reads": 0,
        "locked_test_annotation_reads": 0,
    }
    write_json(snap / "gate1_verified.json", gate)
    weights_yolo = private / "best.pt"
    weights_ocr = private / "best_accuracy.pdparams"
    config_ocr = private / "resolved_config.yml"
    dictionary = private / "dictionary.txt"
    for path in (weights_yolo, weights_ocr, config_ocr, dictionary):
        path.write_text("fake fixture")
    config_ocr.write_text("Global:\n  character_dict_path: " + str(dictionary) + "\n")
    yolo_meta = write_json(private / "yolo_meta.json", {
        "status": "completed", "dataset_version": DS,
        "dataset_manifest_sha256": digest(snap / "manifest.json"),
        "mode": "train", "split": "val", "weights_sha256": digest(weights_yolo),
    })
    ocr_meta = write_json(private / "ocr_meta.json", {
        "status": "completed", "dataset_version": DS,
        "manifest_sha256": digest(snap / "manifest.json"),
        "paddleocr_source_commit": e2e.SOURCE_COMMIT,
        "best_weights_sha256": digest(weights_ocr),
        "resolved_config_sha256": digest(config_ocr),
    })
    source = private / "PaddleOCR"
    source.mkdir()
    out = private / "e2e" / "validation"
    return SimpleNamespace(snapshot=snap, out=out, device="cpu",
                           yolo_weights=weights_yolo, yolo_metadata=yolo_meta,
                           ocr_weights=weights_ocr, ocr_metadata=ocr_meta,
                           ocr_config=config_ocr, dictionary=dictionary,
                           paddleocr_source=source)


def test_confidence_sorted_one_to_one_matching():
    pred = [
        {"xyxy": [11, 11, 30, 30], "confidence": 0.4},
        {"xyxy": [10, 10, 30, 30], "confidence": 0.9},
    ]
    matches = e2e.match_boxes(pred, [(10, 10, 30, 30)])
    assert matches[0] is None
    assert matches[1]["gt_box_index"] == 0
    assert matches[1]["iou"] == 1.0


def test_nonmatching_and_invalid_coordinates():
    assert e2e.match_boxes([{"xyxy": [30, 30, 40, 40], "confidence": .9}],
                           [(10, 10, 20, 20)]) == [None]
    with pytest.raises(ValueError):
        e2e.match_boxes([{"xyxy": [10, 10, 0, 0], "confidence": .9}],
                        [(10, 10, 20, 20)])


def test_annotation_associations_fail_closed():
    doc = {"sample_id": "smp_1", "review_status": "accepted",
           "boxes": [{"label": "date_region", "x1": 1, "y1": 1, "x2": 2, "y2": 2}],
           "ocr": [{"box_index": 0, "raw_text": "2026-11-22"}]}
    boxes, strings = e2e.reviewed_targets(doc, "smp_1")
    assert boxes == [(1, 1, 2, 2)]
    assert strings[0] == "2026-11-22"
    doc["ocr"][0]["box_index"] = 5
    with pytest.raises(e2e.E2EError):
        e2e.reviewed_targets(doc, "smp_1")


def test_only_val_selected_and_tampering_fails(tmp_path):
    f = make_fixture(tmp_path)
    _, val = e2e.frozen_val_rows(f.snapshot)
    assert len(val) == 1
    assert val[0]["split"] == "val"
    with pytest.raises(e2e.E2EError):
        e2e.private_object(f.snapshot, DS,
                           f"s3://dateloop-data/datasets/{DS}/yolo/images/locked_test/x.png",
                           "yolo/images/val/")
    doc = json.loads((f.snapshot / "gate1_verified.json").read_text())
    doc["locked_test_image_reads"] = 1
    write_json(f.snapshot / "gate1_verified.json", doc)
    with pytest.raises(e2e.E2EError):
        e2e.frozen_val_rows(f.snapshot)


def test_real_two_stage_orchestration_with_synthetic_backends(tmp_path, monkeypatch):
    f = make_fixture(tmp_path)

    class FakeDetector:
        def __init__(self, *args, **kwargs):
            pass
        def detect(self, image):
            assert image.size == (60, 60)
            # 17x17 is NOT the 20x20 GT box, proving predicted-box crop.
            return [{"xyxy": [12, 12, 29, 29], "confidence": .85, "class_id": 0}]

    class FakeRecognizer:
        def __init__(self, *args, **kwargs):
            pass
        def recognize(self, image):
            assert image.size == (17, 17)
            return "2026/11/22", 0.98

    monkeypatch.setattr(e2e, "UltralyticsDateDetector", FakeDetector)
    monkeypatch.setattr(e2e, "PaddleOcrCheckpointRecognizer", FakeRecognizer)
    monkeypatch.setattr(e2e.subprocess, "check_output",
                        lambda *args, **kwargs: e2e.SOURCE_COMMIT)
    e2e.stage_detect(f)
    f.dictionary = None  # autodetect from the exact hash-verified resolved YAML
    assert (f.out / "predicted_crops/crop_0000_000.png").is_file()
    assert not (f.snapshot / "yolo/images/locked_test/forbidden.png").exists()
    e2e.stage_recognize(f)
    result = e2e.read_json(f.out / "e2e_val_report.json")
    assert result["status"] == "completed"
    assert result["e2e_raw_text_exact_recall_at_iou50"] == 1.0
    assert result["fully_correct_image_rate"] == 1.0
    assert result["locked_test_object_reads"] == 0
    with pytest.raises(FileExistsError):
        e2e.stage_recognize(f)


def test_private_output_mandatory(tmp_path, monkeypatch):
    f = make_fixture(tmp_path)
    f.out = tmp_path / "public_git_output"
    with pytest.raises(e2e.E2EError, match="private"):
        e2e.stage_detect(f)
