"""Synthetic, file-only tests for the 10/50 cold-start provenance checks."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "model_evolution"))
from prepare_cold_start_10_50 import check_nested, config_for


def views(tmp_path):
    parents = []
    for size in (10, 50):
        root = tmp_path / f"train_{size}"
        for relative in ("yolo/images/train", "yolo/images/val",
                         "yolo/labels/val", "ocr/images"):
            (root / relative).mkdir(parents=True)
        for i in range(size):
            (root / "yolo/images/train" / f"{i:03}.png").write_bytes(f"train-{i}".encode())
            (root / "ocr/images" / f"crop_{i:03}.png").write_bytes(f"crop-{i}".encode())
        (root / "yolo/images/val/val.png").write_bytes(b"same-val")
        (root / "yolo/labels/val/val.txt").write_bytes(b"0 .5 .5 .2 .2\n")
        (root / "ocr/images/val_crop.png").write_bytes(b"same-crop")
        (root / "ocr/val.txt").write_text("images/val_crop.png\t2030\n")
        (root / "ocr/train.txt").write_text("".join(
            f"images/crop_{i:03}.png\tTEXT{i}\n" for i in range(size)
        ))
        parents.append(root)
    return parents


def test_true_nested_views(tmp_path):
    small, large = views(tmp_path)
    receipt = check_nested(small, large)
    assert receipt["train_10_image_count"] == 10
    assert receipt["train_50_image_count"] == 50
    assert receipt["val_image_count"] == 1


def test_reject_changed_training_image(tmp_path):
    small, large = views(tmp_path)
    (large / "yolo/images/train/000.png").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="not contained"):
        check_nested(small, large)


def test_reject_changed_val_label(tmp_path):
    small, large = views(tmp_path)
    (large / "yolo/labels/val/val.txt").write_bytes(b"different")
    with pytest.raises(ValueError, match="VAL YOLO"):
        check_nested(small, large)


def test_reject_changed_val_ocr(tmp_path):
    small, large = views(tmp_path)
    (small / "ocr/images/val_crop.png").write_bytes(b"different")
    with pytest.raises(ValueError, match="VAL OCR"):
        check_nested(small, large)


def test_reject_changed_train_ocr(tmp_path):
    small, large = views(tmp_path)
    (large / "ocr/images/crop_000.png").write_bytes(b"different")
    with pytest.raises(ValueError, match="OCR train"):
        check_nested(small, large)


def test_configs_are_val_only_and_real_train_calls(tmp_path):
    small, large = views(tmp_path)
    yolo, ocr = config_for(small, dataset_version="ds_frozen",
                           manifest=tmp_path / "manifest.json",
                           yolo_weights=tmp_path / "init.pt",
                           ocr_weights=tmp_path / "init.pdparams",
                           seed=42, yolo_epochs=10, ocr_epochs=11, size=10)
    assert yolo["training"]["device"] == "cpu"
    assert yolo["training"]["epochs"] == 10
    assert yolo["evaluation"]["split"] == ocr["evaluation"]["split"] == "val"
    assert ocr["training"]["epochs"] == 11
    assert yolo["status"] == ocr["status"] == "frozen"
    assert "locked_test" not in str((yolo, ocr))
