"""Synthetic tests only; no private images, GPU or PaddleOCR installation."""
import hashlib
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.model_evolution.ocr_preprocess_probe import (
    VARIANTS, load_samples, preprocess, private_path, summarize,
)


def make_fixture(root):
    (root / "ocr/images").mkdir(parents=True)
    image = root / "ocr/images/crop.png"
    Image.new("RGB", (14, 9), (100, 120, 60)).save(image)
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    rows = []
    for rid, split in (("r1", "train"), ("r2", "val")):
        rows.append({"review_id": rid, "split": split, "crops": [
            {"crop_id": rid + "-1", "image_path": "ocr/images/crop.png",
             "sha256": digest, "text": "2021.01.01"}]})
    (root / "manifest.json").write_text(json.dumps({"samples": rows}))
    return image


def test_manifest_crop_integrity(tmp_path):
    make_fixture(tmp_path)
    assert len(load_samples(tmp_path)) == 2


def test_reject_traversal(tmp_path):
    with pytest.raises(ValueError, match="unsafe"):
        private_path(tmp_path, "../something.png")


def test_reject_locked_test(tmp_path):
    make_fixture(tmp_path)
    path = tmp_path / "manifest.json"
    raw = json.loads(path.read_text())
    raw["samples"][1]["split"] = "locked_test"
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="locked_test"):
        load_samples(tmp_path)


def test_reject_corrupted_input(tmp_path):
    image = make_fixture(tmp_path)
    image.write_bytes(b"altered")
    with pytest.raises(ValueError, match="SHA-256"):
        load_samples(tmp_path)


def test_preprocess_keeps_determinism():
    image = Image.new("RGB", (10, 9), (40, 50, 60))
    for variant in VARIANTS:
        a, b = preprocess(image, variant), preprocess(image, variant)
        assert a.tobytes() == b.tobytes()
        assert a.size == ((20, 18) if variant == "nearest_2x" else (10, 9))


def test_changes_report_both_regression_and_improvement():
    rows = []
    for rid, split, baseline, modified in (
        ("r1", "train", "wrong", "GT"),
        ("r2", "val", "GT", "wrong")
    ):
        for v in VARIANTS:
            rows.append({"review_id": rid, "crop_id": rid + "-1",
                         "split": split, "variant": v, "reference": "GT",
                         "prediction": baseline if v == "original" else modified})
    metrics, changes = summarize(rows)
    assert metrics["original"]["train"]["correct"] == 0
    assert metrics["gray_autocontrast"]["train"]["correct"] == 1
    assert len(changes["gray_autocontrast"]["improved"]) == 1
    assert len(changes["gray_autocontrast"]["regressed"]) == 1


def test_incomplete_variants_rejected():
    with pytest.raises(ValueError):
        summarize([{"review_id": "r", "crop_id": "c", "split": "train",
                    "variant": "original", "reference": "x", "prediction": "x"}])
