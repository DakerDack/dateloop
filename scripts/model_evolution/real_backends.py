"""Real, fail-closed backends for B's RawDatePipeline.

Unlike synthetic contract tests, this module loads actual YOLO predictions and
a PaddleOCR training checkpoint. It intentionally does NOT include date parsing
or any accuracy/admission claims. Runtime requires YOLO and Paddle in the SAME
Python process; Cloud Studio's existing separate venvs are not combined here.
"""
from __future__ import annotations

import copy
import io
import math
import sys
from pathlib import Path
from typing import Any

from PIL import Image

try:
    from .reference_pipeline import RawDatePipeline, ReferencePipelineError
except ImportError:
    from reference_pipeline import RawDatePipeline, ReferencePipelineError


def _file(path: str | Path) -> Path:
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def _device(device: str) -> str:
    if device not in ("cpu", "cuda") and not (
        device.startswith("cuda:") and device[5:].isdigit()
    ):
        raise ValueError("device must be cpu, cuda or cuda:N")
    return device


def _score(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReferencePipelineError(field + " must be numeric")
    value = float(value)
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ReferencePipelineError(field + " must be in [0, 1]")
    return value


class UltralyticsDateDetector:
    """Return YOLOv8 predicted boxes in ORIGINAL image pixels.

    Refuse a generic pretrained COCO detector. A V0 date detector must expose
    exactly one class, date_region, at class index 0.
    """

    def __init__(
        self, weights: str | Path, *, device: str = "cpu",
        confidence: float = 0.25, imgsz: int = 640,
    ):
        weights = _file(weights)
        self.device = _device(device)
        self.confidence = _score(confidence, "detector confidence threshold")
        if self.confidence == 0 or self.confidence == 1:
            raise ValueError("confidence threshold must be strictly between 0 and 1")
        if type(imgsz) is not int or imgsz <= 0:
            raise ValueError("imgsz must be a positive integer")
        self.imgsz = imgsz
        if self.device.startswith("cuda"):
            import torch
            index = int(self.device.split(":")[1]) if ":" in self.device else 0
            if not torch.cuda.is_available() or index >= torch.cuda.device_count():
                raise RuntimeError("requested YOLO CUDA device is unavailable")

        from ultralytics import YOLO
        self.model = YOLO(str(weights))
        names = getattr(self.model, "names", None)
        if isinstance(names, (tuple, list)):
            names = dict(enumerate(names))
        if names != {0: "date_region"}:
            raise ValueError("detector must be trained for class 0=date_region")

    def detect(self, image: Image.Image) -> list[dict[str, Any]]:
        if not isinstance(image, Image.Image):
            raise ReferencePipelineError("YOLO image must be a PIL image")
        results = self.model.predict(
            source=image.convert("RGB"), device=self.device,
            conf=self.confidence, imgsz=self.imgsz, verbose=False,
        )
        if len(results) != 1:
            raise ReferencePipelineError("YOLO must return exactly one image result")
        result = results[0]
        if tuple(result.orig_shape) != (image.height, image.width):
            raise ReferencePipelineError("YOLO output is not in original image frame")
        boxes = result.boxes
        if boxes is None:
            return []
        coords = boxes.xyxy.detach().cpu().tolist()
        scores = boxes.conf.detach().cpu().tolist()
        classes = boxes.cls.detach().cpu().tolist()
        if not (len(coords) == len(scores) == len(classes)):
            raise ReferencePipelineError("inconsistent YOLO box arrays")
        output = []
        for xyxy, confidence, class_id in zip(coords, scores, classes):
            if class_id != 0:
                raise ReferencePipelineError("YOLO returned a non-date class")
            output.append({
                "xyxy": [float(x) for x in xyxy],
                "confidence": _score(confidence, "YOLO confidence"),
                "class_id": 0,
            })
        return output


class PaddleOcrCheckpointRecognizer:
    """Load the actual PaddleOCR training .pdparams and its matching YAML/dict.

    TextRecognition's official *exported inference* model directory is not a
    substitute for the training checkpoint format. Build the pinned ppocr
    architecture directly and strictly verify every state-dict key and shape.
    """

    def __init__(
        self, weights: str | Path, *, config: str | Path,
        dictionary: str | Path, paddleocr_source: str | Path,
        device: str = "cpu",
    ):
        weights = _file(weights)
        config = _file(config)
        dictionary = _file(dictionary)
        source = Path(paddleocr_source).expanduser().resolve()
        if not (source / "ppocr" / "modeling" / "architectures").is_dir():
            raise FileNotFoundError("PaddleOCR source package missing")
        self.device = _device(device)
        # C chooses CPU by default; GPU is opt-in and fails rather than falling back.
        import numpy as np
        import paddle
        import yaml
        self.np = np
        self.paddle = paddle
        if self.device.startswith("cuda"):
            index = int(self.device.split(":")[1]) if ":" in self.device else 0
            paddle.set_device(f"gpu:{index}")  # raises when unavailable
        else:
            paddle.set_device("cpu")

        source_str = str(source)
        if source_str not in sys.path:
            sys.path.insert(0, source_str)
        from ppocr.data import create_operators, transform
        from ppocr.modeling.architectures import build_model
        from ppocr.postprocess import build_post_process
        self.transform = transform

        cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
        if not isinstance(cfg, dict):
            raise ValueError("OCR config must be a mapping")
        cfg = copy.deepcopy(cfg)
        cfg["Global"]["character_dict_path"] = str(dictionary)
        cfg["Global"]["infer_mode"] = True
        postprocess = build_post_process(cfg["PostProcess"], cfg["Global"])
        char_count = len(postprocess.character)
        cfg["Architecture"]["Head"]["out_channels_list"] = {
            "CTCLabelDecode": char_count,
            "NRTRLabelDecode": char_count + 3,
        }
        model = build_model(cfg["Architecture"])
        state = paddle.load(str(weights))
        if not isinstance(state, dict):
            raise ValueError("OCR checkpoint must contain a state dictionary")
        expected = model.state_dict()
        if set(state) != set(expected):
            raise ValueError("OCR checkpoint keys do not match model architecture")
        wrong = [
            name for name in expected
            if tuple(expected[name].shape) != tuple(state[name].shape)
        ]
        if wrong:
            raise ValueError("OCR checkpoint parameter shapes differ: " + repr(wrong[:5]))
        model.set_state_dict(state)
        model.eval()
        self.model = model
        self.postprocess = postprocess

        ops = []
        for original in cfg["Eval"]["dataset"]["transforms"]:
            item = copy.deepcopy(original)
            name = next(iter(item))
            if "Label" in name:
                continue
            if name == "RecResizeImg":
                item[name]["infer_mode"] = True
            if name == "KeepKeys":
                item[name]["keep_keys"] = ["image"]
            ops.append(item)
        self.operators = create_operators(ops, cfg["Global"])

    def recognize(self, image: Image.Image) -> tuple[str, float]:
        if not isinstance(image, Image.Image):
            raise ReferencePipelineError("OCR crop must be a PIL image")
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="PNG")
        processed = self.transform({"image": buffer.getvalue()}, self.operators)
        if processed is None:
            raise ReferencePipelineError("OCR preprocessing rejected the crop")
        tensor = self.paddle.to_tensor(
            self.np.expand_dims(processed[0], axis=0)
        )
        with self.paddle.no_grad():
            result = self.postprocess(self.model(tensor))
        if not result or len(result[0]) < 2 or not isinstance(result[0][0], str):
            raise ReferencePipelineError("OCR decoder returned invalid raw text")
        return result[0][0], _score(float(result[0][1]), "OCR confidence")


def load_raw_pipeline(
    *, detector_weights: str | Path, recognizer_weights: str | Path,
    recognizer_config: str | Path, recognizer_dictionary: str | Path,
    paddleocr_source: str | Path, device: str = "cpu",
    confidence: float = 0.25, imgsz: int = 640, padding: int = 0,
) -> RawDatePipeline:
    """Build the real inference pipeline; never load mock components."""
    device = _device(device)
    detector = UltralyticsDateDetector(
        detector_weights, device=device, confidence=confidence, imgsz=imgsz
    )
    recognizer = PaddleOcrCheckpointRecognizer(
        recognizer_weights, config=recognizer_config,
        dictionary=recognizer_dictionary, paddleocr_source=paddleocr_source,
        device=device,
    )
    return RawDatePipeline(detector, recognizer, padding=padding)
