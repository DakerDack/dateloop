"""DateLoop B reference pipeline boundary, independent from trained checkpoints.

The YOLO/PaddleOCR runtime adapters are *injected*: this module cannot obtain
results without working model backends. Tests use explicitly synthetic stubs;
their results are NOT model predictions, metrics or admission evidence.

Coordinate contract:
* detector.detect(image) gives date_region boxes in ORIGINAL IMAGE pixels,
  xyxy floats, each with confidence in [0, 1].
* crop policy: floor left/top, ceil right/bottom, pad by integer pixels, clamp
  to image boundaries; empty/outside boxes fail closed.
* recognizer.recognize(crop) gives (raw_text, confidence); B does not normalize
  or interpret dates. C owns date parsing, classifications and warnings.
"""
from __future__ import annotations

import math
from typing import Any, Protocol

from PIL import Image

PIPELINE_VERSION = "b-raw-date-pipeline-v0.1"
CROP_PREPROCESS_VERSION = "b-original-xyxy-floorceil-pad-v0.1"
RAW_OCR_POSTPROCESS_VERSION = "b-raw-ocr-no-normalize-v0.1"


class ReferencePipelineError(ValueError):
    """Invalid detector output, crop, OCR output or pipeline configuration."""


class Detector(Protocol):
    def detect(self, image: Image.Image) -> list[dict[str, Any]]: ...


class Recognizer(Protocol):
    def recognize(self, image: Image.Image) -> tuple[str, float]: ...


def _finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ReferencePipelineError(f"{name} must be a finite number")
    result = float(value)
    if not math.isfinite(result):
        raise ReferencePipelineError(f"{name} must be a finite number")
    return result


def _confidence(value: Any, name: str) -> float:
    value = _finite_number(value, name)
    if not 0 <= value <= 1:
        raise ReferencePipelineError(f"{name} must lie in [0, 1]")
    return value


def validate_xyxy(box: Any) -> tuple[float, float, float, float]:
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        raise ReferencePipelineError("xyxy must have four coordinates")
    x1, y1, x2, y2 = (
        _finite_number(value, f"xyxy[{i}]") for i, value in enumerate(box)
    )
    if x2 <= x1 or y2 <= y1:
        raise ReferencePipelineError("xyxy has non-positive area")
    return x1, y1, x2, y2


def restore_letterbox_xyxy(
    letterbox_xyxy: Any, *, scale_x: float, scale_y: float,
    pad_left: float, pad_top: float
) -> tuple[float, float, float, float]:
    """Undo EXPLICIT detector preprocessing, never infer implicit padding.

    The caller must use the exact scale/padding produced by its detector
    transform (including stride alignment); missing/wrong metadata is an error.
    """
    box = validate_xyxy(letterbox_xyxy)
    sx = _finite_number(scale_x, "scale_x")
    sy = _finite_number(scale_y, "scale_y")
    px = _finite_number(pad_left, "pad_left")
    py = _finite_number(pad_top, "pad_top")
    if sx <= 0 or sy <= 0:
        raise ReferencePipelineError("scale must be positive")
    return ((box[0] - px) / sx, (box[1] - py) / sy,
            (box[2] - px) / sx, (box[3] - py) / sy)


def crop_xyxy(
    image: Image.Image, box: Any, *, padding: int = 0
) -> tuple[Image.Image, list[int]]:
    """Crop original-image coordinates; retain exact final crop rectangle."""
    if not isinstance(image, Image.Image):
        raise ReferencePipelineError("input must be a PIL image")
    if isinstance(padding, bool) or not isinstance(padding, int) or padding < 0:
        raise ReferencePipelineError("padding must be a nonnegative integer")
    x1, y1, x2, y2 = validate_xyxy(box)
    width, height = image.size
    left = max(0, math.floor(x1) - padding)
    top = max(0, math.floor(y1) - padding)
    right = min(width, math.ceil(x2) + padding)
    bottom = min(height, math.ceil(y2) + padding)
    if right <= left or bottom <= top:
        raise ReferencePipelineError("date box does not intersect source image")
    rect = [left, top, right, bottom]
    return image.crop(tuple(rect)), rect


class RawDatePipeline:
    """Compose real externally supplied backends; NO date semantics or mock."""

    def __init__(self, detector: Detector, recognizer: Recognizer, *, padding: int = 0):
        if detector is None or not callable(getattr(detector, "detect", None)):
            raise ReferencePipelineError("a concrete detector.detect is required")
        if recognizer is None or not callable(getattr(recognizer, "recognize", None)):
            raise ReferencePipelineError("a concrete recognizer.recognize is required")
        if isinstance(padding, bool) or not isinstance(padding, int) or padding < 0:
            raise ReferencePipelineError("padding must be a nonnegative integer")
        self.detector = detector
        self.recognizer = recognizer
        self.padding = padding

    def predict_raw(self, image: Image.Image) -> dict[str, Any]:
        if not isinstance(image, Image.Image):
            raise ReferencePipelineError("input must be a PIL image")
        boxes = self.detector.detect(image)
        if not isinstance(boxes, list):
            raise ReferencePipelineError("detector must return a list")
        detections: list[dict[str, Any]] = []
        ocr: list[dict[str, Any]] = []
        for box_index, row in enumerate(boxes):
            if not isinstance(row, dict):
                raise ReferencePipelineError("detection must be a mapping")
            coords = validate_xyxy(row.get("xyxy"))
            score = _confidence(row.get("confidence"), "detection confidence")
            class_id = row.get("class_id", 0)
            if type(class_id) is not int or class_id != 0:
                raise ReferencePipelineError("only class_id=0 (date_region) is supported")
            crop, crop_rect = crop_xyxy(image, coords, padding=self.padding)
            recognized = self.recognizer.recognize(crop)
            if not isinstance(recognized, (tuple, list)) or len(recognized) != 2:
                raise ReferencePipelineError("recognizer must return (raw_text, confidence)")
            raw_text, ocr_confidence = recognized
            if not isinstance(raw_text, str):
                raise ReferencePipelineError("OCR raw_text must be a string")
            ocr_score = _confidence(ocr_confidence, "OCR confidence")
            detections.append({
                "box_index": box_index,
                "class_id": 0,
                "label": "date_region",
                "xyxy": list(coords),
                "confidence": score,
                "crop_xyxy": crop_rect,
            })
            ocr.append({
                "box_index": box_index,
                "raw_text": raw_text,
                "confidence": ocr_score,
            })
        return {
            "detections": detections,
            "ocr": ocr,
            "pipeline_version": PIPELINE_VERSION,
            "preprocess_version": CROP_PREPROCESS_VERSION,
            "postprocess_version": RAW_OCR_POSTPROCESS_VERSION,
        }
