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

import importlib.util
from pathlib import Path

from .base import AdapterNotConfigured, AdapterResult, AdapterUnavailable, InferenceAdapter

REQUIRED_ROLES = ("detector", "recognizer")
EXPECTED_RUNTIME = {"detector": "ultralytics", "recognizer": "paddleocr"}
REQUIRED_MODULES = ("ultralytics", "paddleocr")


def _model_dict(model):
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    if isinstance(model, dict):
        return model
    raise AdapterNotConfigured("native adapter requires a ModelVersion or dict")


class NativeAdapter(InferenceAdapter):
    backend = "native"

    def __init__(self, model, artifact_paths, device="cpu"):
        self.model = _model_dict(model)
        self.artifact_paths = {role: Path(path) for role, path in (artifact_paths or {}).items()}
        self.device = device
        self._loaded = False
        self.components = self._validate_model()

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

    @property
    def is_ready(self) -> bool:
        return self._loaded

    def load(self) -> None:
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
