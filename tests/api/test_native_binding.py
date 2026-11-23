"""Native backend must stay bound to the active deployment/model."""

import io

from PIL import Image

from app import api as api_module
from app.admission import load_policy


def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (240, 240, 240)).save(buffer, format="PNG")
    return buffer.getvalue()


class MismatchedAdapter:
    model = {"model_id": "mdl_OTHER"}

    def predict(self, image):  # pragma: no cover - should never be called
        raise AssertionError("mismatched adapter must not predict")


def test_adapter_is_resolved_for_each_deployment_model(monkeypatch):
    from types import SimpleNamespace

    class FakeAdapter:
        def __init__(self, model_id):
            self.model = {"model_id": model_id}

    adapters = {
        "mdl_A": FakeAdapter("mdl_A"),
        "mdl_B": FakeAdapter("mdl_B"),
    }
    monkeypatch.setattr(
        api_module, "_get_native_adapter", lambda model_id=None: adapters[model_id]
    )

    assert (
        api_module._native_adapter_for(SimpleNamespace(model_id="mdl_A"))
        .model["model_id"]
        == "mdl_A"
    )
    assert (
        api_module._native_adapter_for(SimpleNamespace(model_id="mdl_B"))
        .model["model_id"]
        == "mdl_B"
    )


def test_predict_rejects_adapter_for_a_different_model(client, internal_headers, monkeypatch):
    monkeypatch.setattr(api_module.settings, "inference_backend", "native")
    monkeypatch.setattr(
        api_module, "_get_native_adapter", lambda model_id=None: MismatchedAdapter()
    )

    response = client.post(
        "/api/v1/predict",
        headers=internal_headers,
        files={"file": ("image.png", png_bytes(), "image/png")},
    )

    assert response.status_code == 503
    assert response.json()["code"] == "INFERENCE_UNAVAILABLE"


def test_switch_blocks_unloadable_target(client, admin_headers, monkeypatch):
    policy = load_policy(api_module.settings.admission_policy_path)
    model_id = api_module.store.list_models()[0].model_id
    before = api_module.store.active_deployment().model_id
    monkeypatch.setattr(api_module.settings, "inference_backend", "native")

    def unavailable(model_id=None):
        from services.inference.adapters import AdapterNotConfigured

        raise AdapterNotConfigured("target weights are unavailable")

    monkeypatch.setattr(api_module, "_get_native_adapter", unavailable)

    response = client.post(
        "/api/v1/deployments/switch",
        headers=admin_headers,
        json={
            "model_id": model_id,
            "admission_report_uri": "s3://bucket/report.json",
            "admission_policy_version": policy.policy_version,
            "operator": "test",
        },
    )

    assert response.status_code == 503
    assert response.json()["code"] == "MODEL_RUNTIME_UNAVAILABLE"
    assert api_module.store.active_deployment().model_id == before


def test_rollback_blocks_unloadable_target(client, admin_headers, monkeypatch):
    current = api_module.store.active_deployment()
    target = current.model_copy(
        update={
            "deployment_id": "dep_" + "0" * 26,
            "previous_deployment_id": None,
            "status": "active",
        }
    )
    current = current.model_copy(update={"previous_deployment_id": target.deployment_id})
    api_module.store.deployments[current.deployment_id] = current
    api_module.store.deployments[target.deployment_id] = target
    monkeypatch.setattr(api_module.settings, "inference_backend", "native")

    def unavailable(model_id=None):
        from services.inference.adapters import AdapterNotConfigured

        raise AdapterNotConfigured("rollback target weights are unavailable")

    monkeypatch.setattr(api_module, "_get_native_adapter", unavailable)

    response = client.post(
        "/api/v1/deployments/rollback",
        headers=admin_headers,
        json={"operator": "test", "reason": "must be blocked"},
    )

    assert response.status_code == 503
    assert response.json()["code"] == "MODEL_RUNTIME_UNAVAILABLE"
    assert api_module.store.active_deployment().deployment_id == current.deployment_id
