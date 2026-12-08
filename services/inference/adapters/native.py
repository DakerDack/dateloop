"""Fail-closed adapter for B's real YOLOv8n + PP-OCRv5 pipeline.

C does not implement a second pre/post pipeline: `load()` imports B's
reference `real_backends.py` from the candidate bundle and calls its
`load_raw_pipeline()`. Date normalization/parsing remains C-owned.

Fail-closed rules:
* construction requires both component roles, local artifact paths and a
  matching artifact manifest;
* `load()` raises `AdapterUnavailable` when runtime modules, the pipeline
  directory or the pinned PaddleOCR source are missing;
* `predict()` raises instead of returning placeholder boxes or text.
"""

import hashlib
import importlib.util
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

from .base import AdapterNotConfigured, AdapterResult, AdapterUnavailable, InferenceAdapter

REQUIRED_ROLES = ("detector", "recognizer")
EXPECTED_RUNTIME = {"detector": "ultralytics", "recognizer": "paddleocr"}
REQUIRED_MODULES = ("ultralytics", "paddle")
DEVICE_PATTERN = re.compile(r"^(cpu|cuda(:\d+)?)$")

# Supported printed date shapes:
#   YYYY-MM-DD / YYYY.MM.DD / YYYY/MM/DD / YYYY年MM月DD日
#   DD/MM/YYYY / DD.MM.YYYY / DD-MM-YYYY
#   DD.MM.YY / DD/MM/YY / DD-MM-YY and YY.MM.DD / YY/MM/DD / YY-MM-DD
# Two-digit years are accepted only for 2010-2039, which covers packaging
# dates without turning version strings such as "1.2.3" into dates.
YEAR_FIRST_PATTERN = re.compile(
    r"(?<!\d)((?:19|20)\d{2})\s*[./年-]\s*(\d{1,2})\s*[./月-]\s*(\d{1,2})(?:日)?(?!\d)"
)
DAY_FIRST_YEAR4_PATTERN = re.compile(
    r"(?<!\d)(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*((?:19|20)\d{2})(?!\d)"
)
TWO_DIGIT_ORDER_PATTERN = re.compile(
    r"(?<!\d)(\d{2})\s*[./-]\s*(\d{2})\s*[./-]\s*(\d{2})(?!\d)"
)
TWO_DIGIT_YEAR_MIN = 10
TWO_DIGIT_YEAR_MAX = 39


def _normalized_date(year, month, day):
    try:
        date(year, month, day)
    except (TypeError, ValueError):
        return None
    return "%04d-%02d-%02d" % (year, month, day)


def _two_digit_year(value):
    if TWO_DIGIT_YEAR_MIN <= value <= TWO_DIGIT_YEAR_MAX:
        return 2000 + value
    return None


def _date_candidates(text):
    """Return (start, normalized, warnings) for each non-overlapping date."""
    candidates = []
    spans = []

    def overlaps(start, end):
        return any(start < used_end and end > used_start for used_start, used_end in spans)

    def add(match, normalized, warnings):
        if normalized is None or overlaps(match.start(), match.end()):
            return
        candidates.append((match.start(), normalized, warnings))
        spans.append((match.start(), match.end()))

    for match in YEAR_FIRST_PATTERN.finditer(text):
        year, month, day = (int(part) for part in match.groups())
        add(match, _normalized_date(year, month, day), [])

    for match in DAY_FIRST_YEAR4_PATTERN.finditer(text):
        day, month, year = (int(part) for part in match.groups())
        warnings = ["ambiguous_day_month"] if day <= 12 and month <= 12 else []
        add(match, _normalized_date(year, month, day), warnings)

    for match in TWO_DIGIT_ORDER_PATTERN.finditer(text):
        first, second, third = (int(part) for part in match.groups())
        day_first = _normalized_date(_two_digit_year(third), second, first)
        year_first = _normalized_date(_two_digit_year(first), second, third)
        if day_first is None and year_first is None:
            continue
        warnings = ["ambiguous_two_digit_year"]
        if day_first is not None:
            normalized = day_first
            if first <= 12 and second <= 12:
                warnings.append("ambiguous_day_month")
            if year_first is not None and year_first != day_first:
                warnings.append("ambiguous_date_order")
        else:
            normalized = year_first
        add(match, normalized, warnings)

    return sorted(candidates, key=lambda item: item[0])


def parse_dates(ocr_items):
    """C-owned date parsing: normalized primary date plus ambiguity warnings."""
    parsed = []
    warnings = []
    for item in ocr_items:
        text = item.get("text") or ""
        for _, normalized, item_warnings in _date_candidates(text):
            parsed.append(normalized)
            warnings.extend(item_warnings)
    if len(parsed) > 1:
        warnings.append("multiple_dates")
    if not parsed and ocr_items:
        warnings.append("no_date_parsed")
    # Preserve first-seen order while removing duplicates.
    warnings = list(dict.fromkeys(warnings))
    if parsed:
        status = "success"
    elif ocr_items:
        status = "partial"
    else:
        status = "failed"
    return (parsed[0] if parsed else None, "YYYY-MM-DD" if parsed else None, status, warnings)


def map_raw_output(raw):
    """Map B's raw pipeline output to the API's AdapterResult shape."""
    detections = []
    for item in raw.get("detections") or []:
        x1, y1, x2, y2 = item["xyxy"]
        detections.append(
            {
                "box": {
                    "x1": float(x1),
                    "y1": float(y1),
                    "x2": float(x2),
                    "y2": float(y2),
                    "label": "date_region",
                },
                "label": "date_region",
                "score": float(item["confidence"]),
            }
        )
    ocr = [
        {
            "box_index": int(item["box_index"]),
            "text": item["raw_text"],
            "normalized_text": None,
            "score": float(item["confidence"]),
        }
        for item in raw.get("ocr") or []
    ]
    normalized_date, date_format, parse_status, warnings = parse_dates(ocr)
    return AdapterResult(
        detections=detections,
        ocr=ocr,
        normalized_date=normalized_date,
        date_format=date_format,
        parse_status=parse_status,
        warnings=warnings,
        simulated=False,
        preprocess_version=raw.get("preprocess_version"),
        postprocess_version=raw.get("postprocess_version"),
    )


def _model_dict(model):
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    if isinstance(model, dict):
        return model
    raise AdapterNotConfigured("native adapter requires a ModelVersion or dict")


class NativeAdapter(InferenceAdapter):
    backend = "native"

    def __init__(
        self,
        model,
        artifact_paths,
        device="cpu",
        artifact_manifest_path=None,
        artifact_manifest_sha256=None,
        pipeline_path=None,
        paddleocr_source=None,
        cache_revalidate_seconds=300,
    ):
        self.model = _model_dict(model)
        self.artifact_paths = {role: Path(path) for role, path in (artifact_paths or {}).items()}
        if not isinstance(device, str) or DEVICE_PATTERN.fullmatch(device) is None:
            raise AdapterNotConfigured(
                "device must be 'cpu', 'cuda' or 'cuda:N', got %r" % (device,)
            )
        self.device = device
        self.artifact_manifest_path = (
            Path(artifact_manifest_path) if artifact_manifest_path else None
        )
        self.artifact_manifest_sha256 = artifact_manifest_sha256
        self.pipeline_path = Path(pipeline_path) if pipeline_path else None
        self.paddleocr_source = Path(paddleocr_source) if paddleocr_source else None
        self._pipeline = None
        self._loaded = False
        self._file_stats = {}
        if not isinstance(cache_revalidate_seconds, (int, float)) or cache_revalidate_seconds < 0:
            raise AdapterNotConfigured("cache_revalidate_seconds must be >= 0")
        self.cache_revalidate_seconds = float(cache_revalidate_seconds)
        self._last_full_verify = 0.0
        self.components = self._validate_model()
        self._validate_pipeline_path()
        self.artifact_manifest = self._validate_artifact_manifest()

    def _validate_model(self):
        components = {}
        for component in self.model.get("components") or []:
            role = component.get("role")
            if role in REQUIRED_ROLES:
                components[role] = component
        missing_roles = [role for role in REQUIRED_ROLES if role not in components]
        if missing_roles:
            raise AdapterNotConfigured(
                "native adapter requires components " + ", ".join(missing_roles)
            )
        for role, component in components.items():
            if not component.get("weights_uri") or not component.get("weights_sha256"):
                raise AdapterNotConfigured(
                    "component %s lacks weights_uri/weights_sha256" % role
                )
            runtime = component.get("runtime")
            if runtime != EXPECTED_RUNTIME[role]:
                raise AdapterNotConfigured(
                    "component %s has runtime %r (expected %r)"
                    % (role, runtime, EXPECTED_RUNTIME[role])
                )

        missing_paths = [
            role for role in REQUIRED_ROLES if role not in self.artifact_paths
        ]
        if missing_paths:
            raise AdapterNotConfigured(
                "native adapter requires local artifact paths for " + ", ".join(missing_paths)
            )
        absent = [
            "%s=%s" % (role, path)
            for role, path in self.artifact_paths.items()
            if not path.is_file()
        ]
        if absent:
            raise AdapterNotConfigured("artifact file not found: " + ", ".join(absent))
        return components

    def _validate_pipeline_path(self):
        if self.pipeline_path is None:
            return
        if not self.pipeline_path.exists():
            raise AdapterNotConfigured(
                "pipeline path not found: %s" % self.pipeline_path
            )
        if self.pipeline_path.is_dir() and not (
            self.pipeline_path / "real_backends.py"
        ).is_file():
            raise AdapterNotConfigured(
                "pipeline path lacks real_backends.py: %s" % self.pipeline_path
            )

    def _validate_artifact_manifest(self):
        """Cross-check B's artifact manifest against the ModelVersion.

        Expected shape (paths are delivered separately through
        ``artifact_paths``)::

            {"model_id": "mdl_...", "pipeline_version": "b-pipeline-v1",
             "components": [
               {"role": "detector", "weights_sha256": "sha256:...",
                "preprocess_version": "...", "postprocess_version": "..."},
               {"role": "recognizer", ...}
             ]}
        """
        if self.artifact_manifest_path is None:
            return None
        if not self.artifact_manifest_path.is_file():
            raise AdapterNotConfigured(
                "artifact manifest not found: %s" % self.artifact_manifest_path
            )
        raw = self.artifact_manifest_path.read_bytes()
        if self.artifact_manifest_sha256:
            expected_hash = self.artifact_manifest_sha256
            if not expected_hash.startswith("sha256:"):
                expected_hash = "sha256:" + expected_hash
            actual_hash = "sha256:" + hashlib.sha256(raw).hexdigest()
            if actual_hash != expected_hash:
                raise AdapterNotConfigured(
                    "artifact manifest SHA-256 mismatch"
                )
        try:
            document = json.loads(raw)
        except Exception as exc:
            raise AdapterNotConfigured(
                "artifact manifest is not valid JSON: " + str(exc)[:120]
            )
        if not isinstance(document, dict):
            raise AdapterNotConfigured("artifact manifest must be a JSON object")

        model_id = document.get("model_id")
        if model_id and model_id != self.model.get("model_id"):
            raise AdapterNotConfigured("artifact manifest model_id mismatch")
        pipeline_version = document.get("pipeline_version")
        if not pipeline_version:
            raise AdapterNotConfigured("artifact manifest lacks pipeline_version")
        expected_pipeline = self.model.get("pipeline_version")
        if expected_pipeline and pipeline_version != expected_pipeline:
            raise AdapterNotConfigured(
                "artifact manifest pipeline_version mismatch (%r != %r)"
                % (pipeline_version, expected_pipeline)
            )

        entries = {}
        for item in document.get("components") or []:
            role = item.get("role") if isinstance(item, dict) else None
            if role in REQUIRED_ROLES:
                entries[role] = item
        missing = [role for role in REQUIRED_ROLES if role not in entries]
        if missing:
            raise AdapterNotConfigured(
                "artifact manifest lacks components " + ", ".join(missing)
            )

        for role, expected in self.components.items():
            item = entries[role]
            if item.get("weights_sha256") != expected.get("weights_sha256"):
                raise AdapterNotConfigured(
                    "artifact manifest weights_sha256 mismatch for %s" % role
                )
            preprocess = expected.get("preprocess") or {}
            postprocess = expected.get("postprocess") or {}
            if item.get("preprocess_version") != preprocess.get("version"):
                raise AdapterNotConfigured(
                    "artifact manifest preprocess version mismatch for %s" % role
                )
            if item.get("postprocess_version") != postprocess.get("version"):
                raise AdapterNotConfigured(
                    "artifact manifest postprocess version mismatch for %s" % role
                )
        return document

    def _verify_artifact_hashes(self):
        """Verify actual local weight bytes against ModelVersion component hashes."""
        for role, path in self.artifact_paths.items():
            expected = (self.components.get(role) or {}).get("weights_sha256")
            if not expected:
                raise AdapterNotConfigured("component %s lacks weights_sha256" % role)
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            actual = "sha256:" + digest.hexdigest()
            if actual != expected:
                raise AdapterNotConfigured(
                    "weights SHA-256 mismatch for %s (%s != %s)"
                    % (role, actual, expected)
                )

    @staticmethod
    def _file_signature(path):
        try:
            stat = path.stat()
        except OSError as exc:
            raise AdapterNotConfigured("artifact file is unavailable: %s" % path) from exc
        return (stat.st_size, stat.st_mtime_ns)

    def record_file_stats(self) -> None:
        """Remember weight stats used to detect replacement after caching."""
        self._file_stats = {
            role: self._file_signature(path)
            for role, path in self.artifact_paths.items()
        }
        self._last_full_verify = time.monotonic()

    def verify_cached(self) -> None:
        """Revalidate a cached adapter; fail closed if files changed underneath it.

        The manifest is rehashed on every cache hit (small).  Weight files are
        rehashed only when size or mtime changed, which keeps per-request cost
        bounded while still catching replacement or truncation.
        """
        if self.artifact_manifest_path is not None and self.artifact_manifest_sha256:
            try:
                raw = self.artifact_manifest_path.read_bytes()
            except OSError as exc:
                raise AdapterNotConfigured(
                    "artifact manifest is unavailable: %s" % self.artifact_manifest_path
                ) from exc
            expected = self.artifact_manifest_sha256
            if not expected.startswith("sha256:"):
                expected = "sha256:" + expected
            actual = "sha256:" + hashlib.sha256(raw).hexdigest()
            if actual != expected:
                raise AdapterNotConfigured("cached artifact manifest changed")
        now = time.monotonic()
        full_rehash = (
            self.cache_revalidate_seconds <= 0
            or now - self._last_full_verify >= self.cache_revalidate_seconds
        )
        for role, path in self.artifact_paths.items():
            signature = self._file_signature(path)
            if not full_rehash and self._file_stats.get(role) == signature:
                continue
            expected = (self.components.get(role) or {}).get("weights_sha256")
            if not expected:
                raise AdapterNotConfigured("component %s lacks weights_sha256" % role)
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            actual = "sha256:" + digest.hexdigest()
            if actual != expected:
                raise AdapterNotConfigured(
                    "cached weights SHA-256 mismatch for %s" % role
                )
            self._file_stats[role] = signature
        self._last_full_verify = now

    @property
    def is_ready(self) -> bool:
        return self._loaded

    def load(self) -> None:
        if self.device.startswith("cuda"):
            if importlib.util.find_spec("torch") is None:
                raise AdapterUnavailable(
                    "cuda requested but torch is not installed"
                )
            import torch

            if not torch.cuda.is_available():
                raise AdapterUnavailable(
                    "cuda requested but no CUDA device is available"
                )
        if self.pipeline_path is None:
            raise AdapterUnavailable("native pipeline path is required")
        if self.paddleocr_source is None:
            raise AdapterUnavailable("pinned PaddleOCR source path is required")
        source = self.paddleocr_source
        if not (source / "ppocr" / "modeling" / "architectures").is_dir():
            raise AdapterUnavailable(
                "paddleocr source does not contain ppocr/modeling/architectures"
            )
        missing = [
            name
            for name in REQUIRED_MODULES
            if importlib.util.find_spec(name) is None
        ]
        if missing:
            raise AdapterUnavailable(
                "native inference dependencies are not installed: " + ", ".join(missing)
            )
        self._verify_artifact_hashes()
        pipeline_dir = (
            self.pipeline_path
            if self.pipeline_path.is_dir()
            else self.pipeline_path.parent
        )
        if str(pipeline_dir) not in sys.path:
            sys.path.insert(0, str(pipeline_dir))
        try:
            # Load torch before OpenCV/Albumentations on Windows to avoid DLL conflicts.
            import torch  # noqa: F401
        except Exception as exc:
            raise AdapterUnavailable("torch is unavailable: " + str(exc)[:200])
        try:
            import real_backends
        except Exception as exc:
            raise AdapterUnavailable(
                "cannot import B reference pipeline: " + str(exc)[:200]
            )
        recognizer_path = self.artifact_paths["recognizer"]
        config = recognizer_path.parent / "resolved_config.yml"
        dictionary = recognizer_path.parent / "dictionary.txt"
        for path in (config, dictionary):
            if not path.is_file():
                raise AdapterUnavailable("missing OCR runtime file: %s" % path)
        try:
            self._pipeline = real_backends.load_raw_pipeline(
                detector_weights=self.artifact_paths["detector"],
                recognizer_weights=recognizer_path,
                recognizer_config=config,
                recognizer_dictionary=dictionary,
                paddleocr_source=source,
                device=self.device,
                confidence=0.25,
                imgsz=640,
                padding=0,
            )
        except Exception as exc:
            raise AdapterUnavailable(
                "native pipeline load failed: " + str(exc)[:300]
            )
        self._loaded = True
        self.record_file_stats()

    def predict(self, image) -> AdapterResult:
        if not self._loaded or self._pipeline is None:
            raise AdapterUnavailable(
                "native adapter is not loaded; refusing to fabricate output"
            )
        try:
            raw = self._pipeline.predict_raw(image)
        except Exception as exc:
            raise AdapterUnavailable(
                "native inference failed: " + str(exc)[:300]
            )
        return map_raw_output(raw)
