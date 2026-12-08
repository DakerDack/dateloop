"""Contract tests with synthetic images/backends only, never V0 results."""
import math
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.model_evolution.reference_pipeline import (
    CROP_PREPROCESS_VERSION,
    PIPELINE_VERSION,
    RAW_OCR_POSTPROCESS_VERSION,
    RawDatePipeline,
    ReferencePipelineError,
    crop_xyxy,
    restore_letterbox_xyxy,
)


class SyntheticDetector:
    def __init__(self, boxes):
        self.boxes = boxes

    def detect(self, image):
        assert image.size == (80, 40)
        return self.boxes


class SyntheticRecognizer:
    def __init__(self, texts):
        self.texts = iter(texts)
        self.crop_sizes = []

    def recognize(self, crop):
        self.crop_sizes.append(crop.size)
        return next(self.texts)


def test_two_boxes_keep_raw_text_box_association():
    detector = SyntheticDetector([
        {"xyxy": [4.2, 3.7, 20.1, 13.9], "confidence": 0.9, "class_id": 0},
        {"xyxy": [45, 10, 70, 31], "confidence": 0.8, "class_id": 0},
    ])
    rec = SyntheticRecognizer([("2026/11/21", 0.95), ("MFG 21 NOV 2026", 0.88)])
    out = RawDatePipeline(detector, rec, padding=2).predict_raw(
        Image.new("RGB", (80, 40), (10, 20, 30))
    )
    assert rec.crop_sizes == [(21, 15), (29, 25)]
    assert [x["box_index"] for x in out["ocr"]] == [0, 1]
    assert [x["raw_text"] for x in out["ocr"]] == ["2026/11/21", "MFG 21 NOV 2026"]
    assert out["detections"][0]["crop_xyxy"] == [2, 1, 23, 16]
    assert out["detections"][1]["crop_xyxy"] == [43, 8, 72, 33]
    assert "normalized_date" not in out and "dates" not in out
    assert out["pipeline_version"] == PIPELINE_VERSION
    assert out["preprocess_version"] == CROP_PREPROCESS_VERSION
    assert out["postprocess_version"] == RAW_OCR_POSTPROCESS_VERSION


def test_no_boxes_results_in_empty_raw_output():
    rec = SyntheticRecognizer([])
    out = RawDatePipeline(SyntheticDetector([]), rec).predict_raw(
        Image.new("RGB", (80, 40))
    )
    assert out["detections"] == []
    assert out["ocr"] == []
    assert rec.crop_sizes == []


def test_crop_floorceil_padding_and_boundary_clamp():
    crop, rect = crop_xyxy(Image.new("RGB", (12, 8)), [0.2, 0.1, 11.4, 7.1], padding=5)
    assert rect == [0, 0, 12, 8]
    assert crop.size == (12, 8)


@pytest.mark.parametrize("coords", [
    [3, 2, 3, 5], [3, 2, 1, 5], [1, 1, float("nan"), 10],
    ["4", 3, 9, 6], [1, 2, 3], [200, 1, 210, 3],
])
def test_reject_malformed_or_nonintersecting_boxes(coords):
    with pytest.raises(ReferencePipelineError):
        crop_xyxy(Image.new("RGB", (80, 40)), coords)


def test_restore_requires_actual_preprocess_metadata():
    assert restore_letterbox_xyxy(
        [14, 10, 54, 30], scale_x=2, scale_y=2, pad_left=4, pad_top=6
    ) == (5, 2, 25, 12)
    with pytest.raises(ReferencePipelineError):
        restore_letterbox_xyxy([14, 10, 54, 30],
                               scale_x=0, scale_y=2, pad_left=4, pad_top=6)


@pytest.mark.parametrize("conf", [-0.1, 1.1, float("nan"), "0.8"])
def test_reject_invalid_detection_confidence(conf):
    detector = SyntheticDetector([
        {"xyxy": [3, 2, 20, 12], "confidence": conf, "class_id": 0}
    ])
    with pytest.raises(ReferencePipelineError):
        RawDatePipeline(detector, SyntheticRecognizer([("2026", 0.9)])).predict_raw(
            Image.new("RGB", (80, 40))
        )


def test_reject_unexpected_class():
    detector = SyntheticDetector([
        {"xyxy": [3, 2, 20, 12], "confidence": 0.5, "class_id": 1}
    ])
    with pytest.raises(ReferencePipelineError, match="class_id"):
        RawDatePipeline(detector, SyntheticRecognizer([("2026", 0.9)])).predict_raw(
            Image.new("RGB", (80, 40))
        )


def test_reject_invalid_ocr_output_without_fabrication():
    detector = SyntheticDetector([
        {"xyxy": [3, 2, 20, 12], "confidence": 0.5, "class_id": 0}
    ])
    with pytest.raises(ReferencePipelineError, match="raw_text"):
        RawDatePipeline(detector, SyntheticRecognizer([(None, 0.9)])).predict_raw(
            Image.new("RGB", (80, 40))
        )


def test_requires_real_backend_objects_at_runtime():
    with pytest.raises(ReferencePipelineError, match="concrete detector"):
        RawDatePipeline(None, SyntheticRecognizer([]))
    with pytest.raises(ReferencePipelineError, match="concrete recognizer"):
        RawDatePipeline(SyntheticDetector([]), None)


def test_reject_invalid_padding_and_input():
    with pytest.raises(ReferencePipelineError, match="padding"):
        RawDatePipeline(SyntheticDetector([]), SyntheticRecognizer([]), padding=-1)
    with pytest.raises(ReferencePipelineError, match="PIL image"):
        RawDatePipeline(SyntheticDetector([]), SyntheticRecognizer([])).predict_raw(None)
