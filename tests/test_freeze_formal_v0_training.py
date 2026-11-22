"""Synthetic-only formal V0 config-freeze checks (no MinIO, no GPU, no real data)."""
import hashlib
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.model_evolution import freeze_formal_v0_training as fr


DATASET_ID = "ds_" + "A" * 26


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture(tmp_path, monkeypatch):
    private = tmp_path / "private"
    snapshot = private / "v0_gate1" / DATASET_ID
    (snapshot / "training").mkdir(parents=True)
    (snapshot / "ocr").mkdir()
    repo = tmp_path / "original_repo"
    (repo / "scripts/model_evolution").mkdir(parents=True)
    (repo / "configs/experiments").mkdir(parents=True)
    source = repo / "third_party/PaddleOCR"
    (source / "configs/rec/PP-OCRv5").mkdir(parents=True)
    (source / "configs/rec/PP-OCRv5/PP-OCRv5_mobile_rec.yml").write_text("Global: {}\n")
    for name in ("run_yolo.py", "run_ocr.py"):
        (repo / "scripts/model_evolution" / name).write_text("# synthetic\n")
    yolo_init = repo / "yolov8n.pt"
    ocr_init = private / "ocr_init.pdparams"
    yolo_init.write_bytes(b"synthetic yolo init")
    ocr_init.write_bytes(b"synthetic ocr init")
    monkeypatch.setattr(fr, "EXPECTED_YOLO_SHA256", digest(yolo_init))
    monkeypatch.setattr(fr, "EXPECTED_OCR_SHA256", digest(ocr_init))
    monkeypatch.setattr(fr.subprocess, "check_output", lambda *a, **kw: fr.PINNED_OCR_COMMIT)
    (repo / "configs/experiments/yolo_v0_draft.yaml").write_text(yaml.safe_dump({
        "experiment_id": "yolo-v0", "status": "draft",
        "dataset": {"version": None, "manifest": None, "yolo_yaml": None},
        "model": {"initial_weights": "yolov8n.pt"},
        "training": {"seed": 42, "epochs": 50, "batch": 8, "device": 0,
                     "patience": 15, "imgsz": 640, "workers": 2},
        "evaluation": {"split": "val"},
    }))
    (repo / "configs/experiments/ocr_v0_draft.yaml").write_text(yaml.safe_dump({
        "experiment_id": "ocr-v0", "status": "draft",
        "dataset": {"version": None, "manifest": None, "data_dir": None,
                    "train_list": None, "val_list": None},
        "model": {"source_config": "configs/rec/PP-OCRv5/PP-OCRv5_mobile_rec.yml",
                  "pretrained_weights": None},
        "training": {"seed": 42, "epochs": 30, "batch_size": 8,
                     "eval_batch_size": 8, "workers": 2},
        "evaluation": {"split": "val"},
    }))
    (snapshot / "training/yolo_trainval.yaml").write_text(yaml.safe_dump({
        "path": str(snapshot / "yolo"),
        "train": "images/train", "val": "images/val",
        "nc": 1, "names": ["date_region"],
    }))
    (snapshot / "ocr/train.txt").write_text("images/train.png\t2025/01/01\n")
    (snapshot / "ocr/val.txt").write_text("images/val.png\t2025/01/28\n")
    (snapshot / "manifest.json").write_text(json.dumps({
        "dataset_id": DATASET_ID,
        "rows": [
            {"split": "train"},
            {"split": "val"},
            {"split": "locked_test"},
        ],
    }))
    inventory = private / "v0_gate1_upload_inventory.json"
    inventory.write_text('{"formal_freeze":true}\n')
    inventory_hash = digest(inventory)
    manifest_hash = digest(snapshot / "manifest.json")
    (private / "v0_gate1_handoff.json").write_text(json.dumps({
        "dataset_id": DATASET_ID, "inventory_path": str(inventory),
        "manifest_sha256": manifest_hash, "inventory_sha256": inventory_hash,
    }))
    gate = {
        "schema_version": "b-gate1-readonly-v1",
        "status": "passed",
        "formal_train_allowed": True,
        "dataset_id": DATASET_ID,
        "manifest_sha256": "sha256:" + manifest_hash,
        "inventory_sha256": "sha256:" + inventory_hash,
        "train_images": 1, "val_images": 1, "locked_test_membership_count": 1,
        "locked_test_image_reads": 0, "locked_test_annotation_reads": 0,
        "downloaded": 3, "reused_verified": 0, "selected_objects": 3,
    }
    receipt = snapshot / "gate1_verified.json"
    receipt.write_text(json.dumps(gate))
    args = {"repo": repo, "snapshot": snapshot, "experiment_id": "v0-formal-r01",
            "ocr_weights": ocr_init, "yolo_weights": yolo_init,
            "output_dir": snapshot / "training/v0-formal-r01",
            "script_repo": tmp_path / "smoke_repo"}
    return args


def test_produces_frozen_immutable_private_trainval_configs(tmp_path, monkeypatch):
    kw = fixture(tmp_path, monkeypatch)
    record = fr.prepare(**kw)
    assert record["status"] == "prepared_not_trained"
    assert record["dataset_id"] == DATASET_ID
    assert record["c_gate2_approval"] is False
    yolo = yaml.safe_load(Path(record["yolo_config"]).read_text())
    ocr = yaml.safe_load(Path(record["ocr_config"]).read_text())
    assert yolo["status"] == ocr["status"] == "frozen"
    assert yolo["dataset"]["version"] == ocr["dataset"]["version"] == DATASET_ID
    assert yolo["training"]["epochs"] == 50
    assert ocr["training"]["epochs"] == 30
    assert "test" not in yaml.safe_load(Path(yolo["dataset"]["yolo_yaml"]).read_text())
    assert Path(record["yolo_config"]).is_relative_to(kw["snapshot"])
    with pytest.raises(FileExistsError):
        fr.prepare(**kw)


def test_gate1_not_passed_cannot_freeze(tmp_path, monkeypatch):
    kw = fixture(tmp_path, monkeypatch)
    path = kw["snapshot"] / "gate1_verified.json"
    report = json.loads(path.read_text())
    report["formal_train_allowed"] = False
    path.write_text(json.dumps(report))
    with pytest.raises(fr.FreezeError, match="Gate 1"):
        fr.prepare(**kw)
    assert not kw["output_dir"].exists()


def test_hash_mismatch_blocks_config_creation(tmp_path, monkeypatch):
    kw = fixture(tmp_path, monkeypatch)
    kw["ocr_weights"].write_bytes(b"wrong OCR")
    with pytest.raises(fr.FreezeError, match="OCR"):
        fr.prepare(**kw)
    assert not kw["output_dir"].exists()


def test_locked_test_access_blocked(tmp_path, monkeypatch):
    kw = fixture(tmp_path, monkeypatch)
    path = kw["snapshot"] / "gate1_verified.json"
    report = json.loads(path.read_text())
    report["locked_test_image_reads"] = 1
    path.write_text(json.dumps(report))
    with pytest.raises(fr.FreezeError, match="locked_test"):
        fr.prepare(**kw)


def test_manifest_changed_blocked(tmp_path, monkeypatch):
    kw = fixture(tmp_path, monkeypatch)
    (kw["snapshot"] / "manifest.json").write_text("altered")
    with pytest.raises(fr.FreezeError, match="SHA"):
        fr.prepare(**kw)


def test_outside_private_root_refused(tmp_path, monkeypatch):
    kw = fixture(tmp_path, monkeypatch)
    kw["output_dir"] = kw["repo"] / "configs/experiments/prohibited"
    with pytest.raises(fr.FreezeError, match="outside Git"):
        fr.prepare(**kw)
