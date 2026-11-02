import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(
    0, str(ROOT / "scripts" / "model_evolution")
)

from eval_text import edit_distance, evaluate


def test_edit_distance():
    assert edit_distance("abc", "abc") == 0
    assert edit_distance("abc", "adc") == 1
    assert edit_distance("abc", "ab") == 1
    assert edit_distance("", "abc") == 3


def test_perfect_recognition():
    result = evaluate([
        {
            "gt_text": "2026-11-02",
            "pred_text": "2026-11-02"
        }
    ])

    assert result["exact_match_accuracy"] == 1.0
    assert result["cer"] == 0.0


def test_recognition_error():
    result = evaluate([
        {
            "gt_text": "2026-11-02",
            "pred_text": "202e-1l-02"
        }
    ])

    assert result["exact_match_accuracy"] == 0.0
    assert result["character_errors"] == 2
    assert result["cer"] == pytest.approx(0.2)


def test_empty_records():
    with pytest.raises(ValueError):
        evaluate([])


def test_empty_ground_truth():
    with pytest.raises(ValueError):
        evaluate([
            {"gt_text": "", "pred_text": "abc"}
        ])
