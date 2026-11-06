"""Inference adapter interface shared by mock and native backends.

The adapter boundary is deliberately narrow: an adapter receives an image and
returns the same fields the API stores in a prediction snapshot. Pre/post
processing belongs to B's model package once the native adapter is wired; this
module only defines the seam.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

PARSED_FIELDS = (
    "detections",
    "ocr",
    "normalized_date",
    "date_format",
    "parse_status",
    "warnings",
)


class AdapterError(RuntimeError):
    code = "ADAPTER_ERROR"


class AdapterNotConfigured(AdapterError):
    """The adapter cannot run because required inputs are missing."""

    code = "ADAPTER_NOT_CONFIGURED"


class AdapterUnavailable(AdapterError):
    """The adapter is configured but its runtime/artifacts are not available."""

    code = "ADAPTER_UNAVAILABLE"


@dataclass
class AdapterResult:
    detections: List[Dict[str, Any]] = field(default_factory=list)
    ocr: List[Dict[str, Any]] = field(default_factory=list)
    normalized_date: Optional[str] = None
    date_format: Optional[str] = None
    parse_status: str = "not_run"
    warnings: List[str] = field(default_factory=list)
    simulated: bool = False
    preprocess_version: Optional[str] = None
    postprocess_version: Optional[str] = None

    def to_parsed_output(self) -> Dict[str, Any]:
        """Return the dict stored as `PredictionSnapshot.parsed_output`."""
        return {
            "detections": self.detections,
            "ocr": self.ocr,
            "normalized_date": self.normalized_date,
            "date_format": self.date_format,
            "parse_status": self.parse_status,
            "warnings": list(self.warnings),
        }


class InferenceAdapter(ABC):
    """Base class for inference backends."""

    backend = "base"

    @abstractmethod
    def load(self) -> None:
        """Prepare the runtime. Must raise instead of degrading silently."""

    @abstractmethod
    def predict(self, image) -> AdapterResult:
        """Run inference. Must never return fabricated output when unavailable."""

    @property
    def is_ready(self) -> bool:
        return False
