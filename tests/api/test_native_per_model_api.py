"""API-level per-model native resolution, cache eviction, and fail-closed paths."""

import hashlib
import io
import json

from PIL import Image

from app import api as api_module
from services.inference.adapters import AdapterNotConfigured, NativeAdapter

MODEL_ID = "mdl_" + "A" * 26
OTHER_ID = "mdl_" + "B" * 26


def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (240, 240, 240)).save(buffer, format="PNG")
    return buffer.getvalue()


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def build_layout(root, model_id, detector_bytes, recognizer_bytes):
    model_dir = root / model_id
    (model_dir / "detector").mkdir(parents=True)
    (model_dir / "recognizer").mkdir()
    (model_dir / "pipeline").mkdir()
    (model_dir / "detector" / "best.pt").write_bytes(detector_bytes)
    (model_dir / "recognizer" / "best_accuracy.pdparams").write_bytes(recognizer_bytes)
    (model_dir / "pipeline" / "real_backends.py").write_text("# fake\n", encoding="utf-8")
    components = [
        ("detector", "detector/best.pt", sha(detector_bytes), "ultralytics", "pt", [3, 640, 640]),
        ("recognizer", "recognizer/best_accuracy.pdparams", sha(recognizer_bytes), "paddleocr", "pdparams", [3, 48, 320]),
    ]
    manifest = {
        "model_id": model_id,
        "pipeline_version": "b-pipeline-v1",
        "components": [
            {
                "role": role,
                "weights_path": path,
                "weights_sha256": digest,
                "preprocess_version": "pp-" + role,
                "postprocess_version": "post-" + role,
            }
            for role, path, digest, _, _, _ in components
        ],
    }
    raw = json.dumps(manifest).encode("utf-8")
    (model_dir / "artifact_manifest.json").write_bytes(raw)
    (model_dir / "artifact_manifest.sha256").write_text(sha(raw) + "\n", encoding="ascii")
    return {
        "model_id": model_id,
        "pipeline_version": "b-pipeline-v1",
        "components": [
            {
                "role": role,
                "weights_uri": "s3://bucket/models/%s/%s" % (model_id, path),
                "weights_sha256": digest,
                "runtime": runtime,
                "framework": runtime,
                "artifact_format": fmt,
                "input_shape": shape,
                "preprocess": {"version": "pp-" + role},
                "postprocess": {"version": "post-" + role},
            }
            for role, path, digest, runtime, fmt, shape in components
        ],
    }


class FakeModel:
    def __init__(self, payload):
        self.model_id = payload["model_id"]
        self._payload = payload

    def model_dump(self, mode="json"):
        return self._payload


def fake_native_load(monkeypatch):
    def load(self):
        self._loaded = True
        self.record_file_stats()

    monkeypatch.setattr(NativeAdapter, "load", load)


def test_resolves_and_caches_each_model_separately(tmp_path, monkeypatch):
    first = build_layout(tmp_path, MODEL_ID, b"v0-det", b"v0-ocr")
    second = build_layout(tmp_path, OTHER_ID, b"v1-det", b"v1-ocr")
    models = {item["model_id"]: FakeModel(item) for item in (first, second)}
    monkeypatch.setattr(api_module.store, "get_model", lambda model_id: models[model_id])
    monkeypatch.setattr(api_module.settings, "native_models_root", str(tmp_path))
    monkeypatch.setattr(api_module.settings, "native_paddleocr_source", "fake")
    fake_native_load(monkeypatch)
    api_module._native_adapters.clear()

    adapter_a = api_module._get_native_adapter(MODEL_ID)
    adapter_b = api_module._get_native_adapter(OTHER_ID)

    assert adapter_a.model["model_id"] == MODEL_ID
    assert adapter_b.model["model_id"] == OTHER_ID
    assert adapter_a is not adapter_b
    assert set(api_module._native_adapters) == {MODEL_ID, OTHER_ID}


def test_cache_hit_evicts_when_manifest_changes(tmp_path, monkeypatch):
    payload = build_layout(tmp_path, MODEL_ID, b"det", b"ocr")
    monkeypatch.setattr(api_module.store, "get_model", lambda model_id: FakeModel(payload))
    monkeypatch.setattr(api_module.settings, "native_models_root", str(tmp_path))
    monkeypatch.setattr(api_module.settings, "native_paddleocr_source", "fake")
    fake_native_load(monkeypatch)
    api_module._native_adapters.clear()
    api_module._get_native_adapter(MODEL_ID)

    (tmp_path / MODEL_ID / "artifact_manifest.json").write_bytes(b"{}")

    try:
        api_module._get_native_adapter(MODEL_ID)
    except AdapterNotConfigured:
        pass
    else:  # pragma: no cover
        raise AssertionError("changed manifest must fail closed")
    assert MODEL_ID not in api_module._native_adapters


def test_predict_with_missing_layout_returns_503_not_mock(
    client, internal_headers, tmp_path, monkeypatch
):
    empty_root = tmp_path / "empty"
    empty_root.mkdir()
    monkeypatch.setattr(api_module.settings, "inference_backend", "native")
    monkeypatch.setattr(api_module.settings, "native_models_root", str(empty_root))
    monkeypatch.setattr(api_module.settings, "native_paddleocr_source", "fake")
    api_module._native_adapters.clear()

    response = client.post(
        "/api/v1/predict",
        headers=internal_headers,
        files={"file": ("image.png", png_bytes(), "image/png")},
    )

    assert response.status_code == 503
    assert response.json()["code"] == "INFERENCE_UNAVAILABLE"


def test_switch_real_resolver_failure_returns_503_and_keeps_pointer(
    client, admin_headers, tmp_path, monkeypatch
):
    target_id = api_module.store.list_models()[0].model_id
    payload = build_layout(tmp_path, target_id, b"det", b"ocr")
    monkeypatch.setattr(api_module.store, "get_model", lambda model_id: FakeModel(payload))
    empty_root = tmp_path / "empty"
    empty_root.mkdir()
    monkeypatch.setattr(api_module.settings, "inference_backend", "native")
    monkeypatch.setattr(api_module.settings, "native_models_root", str(empty_root))
    monkeypatch.setattr(api_module.settings, "native_paddleocr_source", "fake")
    api_module._native_adapters.clear()
    before = api_module.store.active_deployment().deployment_id

    response = client.post(
        "/api/v1/deployments/switch",
        headers=admin_headers,
        json={
            "model_id": target_id,
            "admission_report_uri": "s3://bucket/report.json",
            "admission_policy_version": "admission-v1",
            "operator": "test",
        },
    )

    assert response.status_code == 503
    assert response.json()["code"] == "MODEL_RUNTIME_UNAVAILABLE"
    assert api_module.store.active_deployment().deployment_id == before
