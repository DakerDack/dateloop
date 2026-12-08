"""Pure unit tests for the independent formal OCR VAL CER evaluator."""
import pytest
from PIL import Image

from scripts.model_evolution.eval_formal_ocr_val_cer import (
    E2EError, character_distance, read_val_labels,
)


@pytest.mark.parametrize(
    ("reference", "prediction", "expected"),
    [
        ("2026/11/22", "2026/11/22", 0),
        ("2026/11/22", "2026/11/2", 1),
        ("2026/11/22", "2026-11-22", 2),
        ("ab", "ba", 2),
        ("日期", "日", 1),
        ("", "abc", 3),
    ],
)
def test_character_distance(reference, prediction, expected):
    assert character_distance(reference, prediction) == expected
    assert character_distance(prediction, reference) == expected


def test_character_distance_rejects_nonstrings():
    with pytest.raises(TypeError):
        character_distance(None, "2026")


def test_val_labels_use_only_val_crops_and_keep_raw_text(tmp_path):
    root = tmp_path / "frozen" / "ocr"
    images = root / "images"
    images.mkdir(parents=True)
    for name in ("a.png", "b.png"):
        Image.new("RGB", (10, 10)).save(images / name)
    (root / "val.txt").write_text(
        "images/a.png\t2026/11/22\nimages/b.png\t EXP 26 \n", encoding="utf-8",
    )
    samples, sha = read_val_labels(tmp_path / "frozen", 2)
    assert len(samples) == 2
    assert samples[1][2] == " EXP 26 "
    assert len(sha) == 64


@pytest.mark.parametrize(
    "line",
    [
        "../outside.png\tdate\n",
        "images/../../outside.png\tdate\n",
        "/tmp/outside.png\tdate\n",
        "images/a.png\t\n",
        "images/a.png\tdate\nimages/a.png\tdate\n",
    ],
)
def test_val_labels_fail_closed_on_untrusted_paths(tmp_path, line):
    root = tmp_path / "frozen" / "ocr"
    (root / "images").mkdir(parents=True)
    Image.new("RGB", (10, 10)).save(root / "images" / "a.png")
    (root / "val.txt").write_text(line, encoding="utf-8")
    with pytest.raises(E2EError):
        read_val_labels(tmp_path / "frozen", len(line.splitlines()))


def test_val_labels_reject_incomplete_count(tmp_path):
    root = tmp_path / "frozen" / "ocr"
    root.mkdir(parents=True)
    (root / "val.txt").write_text("images/a.png\ttext\n", encoding="utf-8")
    with pytest.raises(E2EError, match="count mismatch"):
        read_val_labels(tmp_path / "frozen", 191)
