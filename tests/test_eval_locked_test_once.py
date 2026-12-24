"""Purely synthetic one-time locked_test gate/audit smoke; no real test objects."""
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.model_evolution import eval_locked_test_once as once


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture(tmp_path, monkeypatch):
    private = tmp_path / "private_dateloop"
    monkeypatch.setattr(once, "PRIVATE_ROOT", private)
    monkeypatch.setattr(once, "IMAGE_COUNT", 1)
    monkeypatch.setattr(once, "GROUP_COUNT", 1)
    monkeypatch.setattr(once, "GT_REGION_COUNT", 1)
    snap = private / "final_locked_test" / once.DATASET_ID
    img = snap / "yolo/images/locked_test/test.png"
    img.parent.mkdir(parents=True)
    Image.new("RGB", (60, 60), "white").save(img)
    ann = snap / "annotations/ann_test.json"
    doc = {
        "sample_id": "smp_fake", "annotation_id": "ann_test",
        "review_status": "accepted", "label_config_version": "synthetic-v1",
        "boxes": [{"x1": 9, "y1": 9, "x2": 31, "y2": 31, "label": "date_region"}],
        "ocr": [{"box_index": 0, "raw_text": "2026"}],
    }
    canonical = {k: doc.get(k) for k in ("sample_id", "boxes", "ocr", "label_config_version")}
    ann_sha = hashlib.sha256(json.dumps(canonical, ensure_ascii=False,
        sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    doc["annotation_sha256"] = "sha256:" + ann_sha
    write_json(ann, doc)
    prefix = f"s3://dateloop-data/datasets/{once.DATASET_ID}/"
    test_row = {"sample_id": "smp_fake", "group_id": "g_test", "split": "locked_test",
                "image_uri": prefix + "yolo/images/locked_test/test.png",
                "annotation_uri": prefix + "annotations/ann_test.json",
                "annotation_id": "ann_test", "image_sha256": "sha256:" + sha(img),
                "annotation_sha256": "sha256:" + ann_sha}
    val_row = {"sample_id": "smp_val", "group_id": "g_val", "split": "val"}
    manifest = write_json(snap / "manifest.json", {
        "dataset_id": once.DATASET_ID, "rows": [test_row, val_row]})
    membership = write_json(snap / "locked_test_list.json", {
        "dataset_id": once.DATASET_ID,
        "rows": [{k: test_row[k] for k in ("sample_id", "group_id", "image_sha256", "annotation_sha256")}]})
    monkeypatch.setattr(once, "MANIFEST_SHA", sha(manifest))
    monkeypatch.setattr(once, "LOCK_LIST_SHA", sha(membership))
    artifact = private / "models"
    artifact.mkdir(parents=True)
    weights_y = artifact / "best.pt"
    weights_o = artifact / "best_accuracy.pdparams"
    config_o = artifact / "resolved_config.yml"
    for path, data in [(weights_y, "fake yolo"), (weights_o, "fake paddle"),
                       (config_o, "Global:\n  character_dict_path: /tmp/synthetic-ocr-dict.txt\n")]:
        path.write_text(data)
    monkeypatch.setattr(once, "YOLO_SHA", sha(weights_y))
    monkeypatch.setattr(once, "OCR_SHA", sha(weights_o))
    monkeypatch.setattr(once, "OCR_CFG_SHA", sha(config_o))
    meta_y = write_json(artifact / "yolo.json", {
        "status": "completed", "dataset_version": once.TRAIN_ID,
        "dataset_manifest_sha256": once.TRAIN_SHA,
        "mode": "train", "split": "val", "weights_sha256": sha(weights_y)})
    meta_o = write_json(artifact / "ocr.json", {
        "status": "completed", "dataset_version": once.TRAIN_ID,
        "manifest_sha256": once.TRAIN_SHA,
        "best_weights_sha256": sha(weights_o),
        "resolved_config_sha256": sha(config_o),
        "paddleocr_source_commit": once.SOURCE_COMMIT})
    monkeypatch.setattr(once, "YOLO_META_SHA", sha(meta_y))
    monkeypatch.setattr(once, "OCR_META_SHA", sha(meta_o))
    source = private / "PaddleOCR"
    source.mkdir()
    monkeypatch.setattr(once.subprocess, "check_output", lambda *a, **kw: once.SOURCE_COMMIT)
    approval = write_json(private / "final_test_authorizations" / "a-approval.json", once.auth_fields())
    args = SimpleNamespace(stage="preflight", snapshot=snap,
        out=private / "evaluations" / "locked-test-once", approval=approval,
        expected_approval_sha256=sha(approval), yolo_weights=weights_y,
        yolo_metadata=meta_y, ocr_weights=weights_o, ocr_metadata=meta_o,
        ocr_config=config_o, paddleocr_source=source)
    return args, test_row


def test_preflight_never_opens_test_objects(tmp_path, monkeypatch):
    a, row = fixture(tmp_path, monkeypatch)
    img = a.snapshot / "yolo/images/locked_test/test.png"
    ann = a.snapshot / "annotations/ann_test.json"
    img.unlink()
    ann.unlink()
    snap, out, rows, approval = once.preflight(a)
    assert len(rows) == 1 and approval == a.expected_approval_sha256
    assert not (once.PRIVATE_ROOT / "final_test_state/locked_test_once.json").exists()


def test_mutated_authorization_fail_closed(tmp_path, monkeypatch):
    a, _ = fixture(tmp_path, monkeypatch)
    content = json.loads(a.approval.read_text())
    content["det_confidence"] = 0.3
    write_json(a.approval, content)
    a.expected_approval_sha256 = sha(a.approval)
    with pytest.raises(once.E2EError, match="scope"):
        once.preflight(a)
    assert not a.out.exists()


def test_cross_split_leakage_rejected(tmp_path, monkeypatch):
    a, _ = fixture(tmp_path, monkeypatch)
    p = a.snapshot / "manifest.json"
    d = json.loads(p.read_text())
    d["rows"][1]["group_id"] = "g_test"
    write_json(p, d)
    monkeypatch.setattr(once, "MANIFEST_SHA", sha(p))
    write_json(a.approval, once.auth_fields())
    a.expected_approval_sha256 = sha(a.approval)
    with pytest.raises(once.E2EError, match="group leakage"):
        once.preflight(a)


def test_one_time_real_flow_with_synthetic_models(tmp_path, monkeypatch):
    a, _ = fixture(tmp_path, monkeypatch)

    class FakeDetector:
        def __init__(self, *args, **kwargs):
            assert kwargs["device"] == "cpu"
        def detect(self, image):
            return [{"xyxy": [10, 10, 30, 30], "confidence": .95, "class_id": 0}]

    class FakeRecognizer:
        def __init__(self, *args, **kwargs):
            assert kwargs["device"] == "cuda:0"
        def recognize(self, image):
            assert image.size == (20, 20)  # predicted crop, not 22x22 GT crop
            return "2026", .97

    monkeypatch.setattr(once, "UltralyticsDateDetector", FakeDetector)
    monkeypatch.setattr(once, "PaddleOcrCheckpointRecognizer", FakeRecognizer)
    snap, out, rows, ap = once.preflight(a)
    once.stage_detect(a, snap, out, rows, ap)
    state = once.read_dict(once.PRIVATE_ROOT / "final_test_state/locked_test_once.json")
    assert state["status"] == "detector_completed"
    assert state["image_object_reads"] == 1
    assert state["annotation_object_reads"] == 1
    with pytest.raises(FileExistsError):
        once.stage_detect(a, snap, out, rows, ap)
    a.stage = "recognize"
    once.stage_recognize(a, out, ap)
    report = once.read_dict(out / "e2e_locked_test_report.json")
    assert report["status"] == "completed"
    assert report["eval_split"] == "locked_test"
    assert report["e2e_raw_text_exact_recall_at_iou50"] == 1
    assert report["fully_correct_image_rate"] == 1
    with pytest.raises(once.E2EError):
        once.stage_recognize(a, out, ap)


def test_failure_consumes_claim_and_blocks_retry(tmp_path, monkeypatch):
    a, _ = fixture(tmp_path, monkeypatch)
    # Simulate tampered sample after A's metadata has been frozen.
    Image.new("RGB", (60, 60), "black").save(
        a.snapshot / "yolo/images/locked_test/test.png")
    monkeypatch.setattr(once, "UltralyticsDateDetector", lambda *a, **kw: object())
    snap, out, rows, approval = once.preflight(a)
    with pytest.raises(once.E2EError, match="image SHA mismatch"):
        once.stage_detect(a, snap, out, rows, approval)
    state = once.read_dict(once.PRIVATE_ROOT / "final_test_state/locked_test_once.json")
    assert state["status"] == "failed"
    assert state["image_object_reads"] == 1
    assert state["annotation_object_reads"] == 0
    with pytest.raises(FileExistsError):
        once.stage_detect(a, snap, out, rows, approval)