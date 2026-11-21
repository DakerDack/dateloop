"""Fail-closed skeleton for the real YOLOv8n + PP-OCRv5 pipeline.

This module intentionally does not implement inference yet. B owns the model
package (weights + preprocess/postprocess reference code); C must not write a
second implementation. Until that package is delivered and validated:

* construction requires both component roles and local artifact paths;
* `load()` raises `AdapterUnavailable` instead of pretending to work;
* `predict()` raises instead of returning placeholder boxes or text.

The API therefore keeps using `MockAdapter` (simulated=true) until a later
iteration wires this adapter in. No silent fallback to mock is allowed.
"""

import hashlib
import importlib.util
import json
import re
from pathlib import Path

from .base import AdapterNotConfigured, AdapterResult, AdapterUnavailable, InferenceAdapter

REQUIRED_ROLES = ("detector", "recognizer")
EXPECTED_RUNTIME = {"detector": "ultralytics", "recognizer": "paddleocr"}
REQUIRED_MODULES = ("ultralytics", "paddleocr")
DEVICE_PATTERN = re.compile(r"^(cpu|cuda(:\d+)?)$")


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
        self._loaded = False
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
        if self.pipeline_path is not None and not self.pipeline_path.exists():
            raise AdapterNotConfigured(
                "pipeline path not found: %s" % self.pipeline_path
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
        missing = [
            name
            for name in REQUIRED_MODULES
            if importlib.util.find_spec(name) is None
        ]
        if missing:
            raise AdapterUnavailable(
                "native inference dependencies are not installed: " + ", ".join(missing)
            )
        raise AdapterUnavailable(
            "native pre/post integration is not implemented; waiting for B's model package"
        )

    def predict(self, image) -> AdapterResult:
        if not self._loaded:
            raise AdapterUnavailable(
                "native adapter is not loaded; refusing to fabricate output"
            )
        raise AdapterUnavailable(
            "native inference is not implemented; refusing to fabricate output"
        )
