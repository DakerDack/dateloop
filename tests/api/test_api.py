import io
import json
from datetime import datetime, timezone

from PIL import Image

from app import api
from app.ids import new_id, sha256_bytes

SHA = "sha256:" + ("a" * 64)


def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 32), (255, 255, 255)).save(buffer, format="PNG")
    return buffer.getvalue()


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def dataset_payload():
    return {
        "schema_version": "v1",
        "dataset_id": new_id("ds_"),
        "parent_dataset_id": None,
        "manifest_uri": "s3://dateloop/datasets/test/manifest.json",
        "manifest_sha256": SHA,
        "counts": {
            "total": 1,
            "train": 1,
            "val": 0,
            "locked_test": 0,
            "candidate_pool": 0,
        },
        "source_composition": {
            "initial_self_capture": 1,
            "public_dataset": 0,
            "online_feedback": 0,
            "synthetic": 0,
        },
        "split_policy_version": "split-v1",
        "label_config_version": "ls-date-v1",
        "frozen": True,
        "created_by": "A",
        "created_at": now(),
        "notes": None,
    }


def component_payload(role, data, uri, framework, artifact_format, runtime, version, shape):
    return {
        "artifact_id": new_id("art_"),
        "role": role,
        "weights_uri": api.object_store.put_bytes(uri, data, "application/octet-stream"),
        "weights_sha256": sha256_bytes(data),
        "framework": framework,
        "artifact_format": artifact_format,
        "runtime": runtime,
        "version": version,
        "input_shape": shape,
        "preprocess": {
            "version": role + "-pp-v1",
            "color_space": "RGB" if role == "detector" else "BGR",
            "resize_mode": "letterbox" if role == "detector" else "RecResizeImg",
            "pad_value": 0 if role == "detector" else None,
            "normalize": {"mean": [0, 0, 0], "std": [1, 1, 1], "scale": 1.0},
        },
        "postprocess": {
            "version": role + "-post-v1",
            "decode": "yolo" if role == "detector" else "ctc",
            "coordinate_mapping": "letterbox_to_original" if role == "detector" else "none",
        },
    }


def model_payload(dataset_id):
    detector = component_payload(
        "detector", b"detector-weights", "models/test/detector.pt",
        "ultralytics", "pt", "ultralytics", "yolov8n", [640, 640],
    )
    recognizer = component_payload(
        "recognizer", b"recognizer-weights", "models/test/ocr_rec.pdparams",
        "paddleocr", "pdparams", "paddleocr", "PP-OCRv5_mobile_rec", [3, 48, 320],
    )
    return {
        "schema_version": "v1",
        "model_id": new_id("mdl_"),
        "dataset_id": dataset_id,
        "config_uri": "s3://dateloop/models/test/config.json",
        "config_hash": SHA,
        "git_commit": "abcdef1",
        "components": [detector, recognizer],
        "pipeline_version": "v0-yolo-ppocr",
        "val_metrics": {
            "eval_dataset_id": dataset_id,
            "eval_split": "val",
            "sample_count": 1,
            "detection": {"mAP50": 0.5, "mAP50_95": 0.4},
            "ocr": {"exact_match": 0.5, "cer": 0.1},
            "e2e": {"accuracy": 0.5, "definition_version": "e2e-v1"},
        },
        "test_metrics": None,
        "admission": None,
        "latency_ms": {"p50_ms": 10.0, "p95_ms": 20.0, "device": "cpu"},
        "size_bytes": 1024,
        "optimization": None,
        "eval_script_commit": "abcdef1",
        "environment_lock_uri": "s3://dateloop/models/test/environment.lock",
        "status": "candidate",
        "created_by": "B",
        "created_at": now(),
    }


def admission_report_payload(model):
    return {
        "policy_version": "admission-v1",
        "report_uri": "s3://dateloop/admission/" + model["model_id"] + ".json",
        "decision": "passed",
        "evaluated_at": now(),
        "model_id": model["model_id"],
        "dataset_id": model["dataset_id"],
        "component_weights": [
            {"artifact_id": c["artifact_id"], "weights_sha256": c["weights_sha256"]}
            for c in model["components"]
        ],
        "metrics": {
            "eval_dataset_id": model["dataset_id"],
            "eval_split": "val",
            "sample_count": 1,
            "detection": {"mAP50": 0.5, "mAP50_95": 0.4},
            "ocr": {"exact_match": 0.5, "cer": 0.1},
            "e2e": {"accuracy": 0.5, "definition_version": "e2e-v1"},
        },
        "checks": {"val_metrics_present": True},
    }


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Request-ID"].startswith("req_")


def test_predict_requires_auth(client):
    response = client.post(
        "/api/v1/predict",
        files={"file": ("sample.png", png_bytes(), "image/png")},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_predict_and_get_snapshot(client, internal_headers):
    response = client.post(
        "/api/v1/predict",
        files={"file": ("sample.png", png_bytes(), "image/png")},
        headers=internal_headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["simulated"] is True
    assert data["parsed_output"]["parse_status"] == "success"
    snapshot_id = data["snapshot_id"]

    fetched = client.get("/api/v1/predictions/" + snapshot_id, headers=internal_headers)
    assert fetched.status_code == 200
    assert fetched.json()["snapshot_id"] == snapshot_id


def test_predict_by_sample_id(client, internal_headers):
    created = client.post(
        "/api/v1/predict",
        files={"file": ("sample.png", png_bytes(), "image/png")},
        headers=internal_headers,
    ).json()
    sample_id = created["sample_id"]
    response = client.post(
        "/api/v1/predict",
        data={"sample_id": sample_id},
        headers=internal_headers,
    )
    assert response.status_code == 201
    assert response.json()["sample_id"] == sample_id


def test_feedback_dedup_and_stats(client, internal_headers):
    snapshot = client.post(
        "/api/v1/predict",
        files={"file": ("sample.png", png_bytes(), "image/png")},
        headers=internal_headers,
    ).json()
    payload = {
        "snapshot_id": snapshot["snapshot_id"],
        "error_types": ["wrong_character", "glare"],
        "corrected_text": "2026-11-04",
        "reporter_pseudo_id": "anon_7f3c",
    }
    first = client.post(
        "/api/v1/feedback",
        json=payload,
        headers={**internal_headers, "Idempotency-Key": "one"},
    )
    assert first.status_code == 201
    assert first.json()["report_count"] == 1
    second = client.post(
        "/api/v1/feedback",
        json=payload,
        headers={**internal_headers, "Idempotency-Key": "two"},
    )
    assert second.status_code == 201
    assert second.json()["feedback_id"] == first.json()["feedback_id"]
    assert second.json()["report_count"] == 2

    stats = client.get("/api/v1/feedback/stats", headers=internal_headers).json()
    assert stats["pending"] == 1
    assert stats["by_error_type"]["wrong_character"] == 1
    assert stats["by_error_type"]["glare"] == 1


def test_feedback_validation_error(client, internal_headers):
    response = client.post(
        "/api/v1/feedback",
        json={"error_types": []},
        headers={**internal_headers, "Idempotency-Key": "bad"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_dataset_model_switch_and_rollback(client, internal_headers, admin_headers):
    dataset = dataset_payload()
    published = client.post(
        "/api/v1/datasets/publish", json=dataset, headers=internal_headers
    )
    assert published.status_code == 201
    dataset_id = dataset["dataset_id"]

    model = model_payload(dataset_id)
    registered = client.post("/api/v1/models", json=model, headers=internal_headers)
    assert registered.status_code == 201

    report = admission_report_payload(model)
    report_uri = api.object_store.put_bytes(
        "admission/" + model["model_id"] + ".json",
        json.dumps(report).encode("utf-8"),
        "application/json",
    )
    report["report_uri"] = report_uri
    report_uri = api.object_store.put_bytes(
        "admission/" + model["model_id"] + ".json",
        json.dumps(report).encode("utf-8"),
        "application/json",
    )
    switched = client.post(
        "/api/v1/deployments/switch",
        json={
            "model_id": model["model_id"],
            "admission_report_uri": report_uri,
            "admission_policy_version": "admission-v1",
            "operator": "test",
            "reason": "test",
        },
        headers=admin_headers,
    )
    assert switched.status_code == 200
    assert switched.json()["status"] == "active"

    rolled = client.post(
        "/api/v1/deployments/rollback",
        json={"operator": "test", "reason": "test"},
        headers=admin_headers,
    )
    assert rolled.status_code == 200
    assert rolled.json()["status"] == "active"

    audit = client.get("/api/v1/deployments/audit", headers=admin_headers)
    assert audit.status_code == 200
    assert [event["event_type"] for event in audit.json()] == ["switch", "rollback"]


def test_model_requires_both_components(client, internal_headers):
    dataset = dataset_payload()
    client.post("/api/v1/datasets/publish", json=dataset, headers=internal_headers)
    model = model_payload(dataset["dataset_id"])
    model["components"] = [model["components"][0]]
    response = client.post("/api/v1/models", json=model, headers=internal_headers)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_invalid_image(client, internal_headers):
    response = client.post(
        "/api/v1/predict",
        files={"file": ("bad.jpg", b"not-an-image", "image/jpeg")},
        headers=internal_headers,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_IMAGE"


def ready_feedback(client, internal_headers):
    snapshot = client.post(
        "/api/v1/predict",
        files={"file": ("sample.png", png_bytes(), "image/png")},
        headers=internal_headers,
    ).json()
    return {
        "snapshot_id": snapshot["snapshot_id"],
        "error_types": ["wrong_character"],
        "corrected_text": "2026-11-04",
        "reporter_pseudo_id": "anon_idem",
    }


def test_idempotency_key_same_payload(client, internal_headers):
    payload = ready_feedback(client, internal_headers)
    headers = {**internal_headers, "Idempotency-Key": "same-key"}
    first = client.post("/api/v1/feedback", json=payload, headers=headers)
    second = client.post("/api/v1/feedback", json=payload, headers=headers)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["feedback_id"] == second.json()["feedback_id"]
    assert second.json()["report_count"] == 1


def test_idempotency_key_conflict(client, internal_headers):
    payload = ready_feedback(client, internal_headers)
    headers = {**internal_headers, "Idempotency-Key": "conflict-key"}
    assert client.post("/api/v1/feedback", json=payload, headers=headers).status_code == 201
    changed = dict(payload)
    changed["error_types"] = ["glare"]
    conflict = client.post("/api/v1/feedback", json=changed, headers=headers)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"


def test_model_artifact_hash_mismatch(client, internal_headers):
    dataset = dataset_payload()
    client.post("/api/v1/datasets/publish", json=dataset, headers=internal_headers)
    model = model_payload(dataset["dataset_id"])
    model["components"][0]["weights_sha256"] = SHA
    response = client.post("/api/v1/models", json=model, headers=internal_headers)
    assert response.status_code == 422
    assert response.json()["code"] == "MODEL_ARTIFACT_HASH_MISMATCH"


def test_switch_requires_admission_fields(client, internal_headers, admin_headers):
    dataset = dataset_payload()
    client.post("/api/v1/datasets/publish", json=dataset, headers=internal_headers)
    model = model_payload(dataset["dataset_id"])
    assert client.post("/api/v1/models", json=model, headers=internal_headers).status_code == 201

    response = client.post(
        "/api/v1/deployments/switch",
        json={"model_id": model["model_id"], "operator": "test"},
        headers=admin_headers,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_switch_rejects_unpassed_admission(client, internal_headers, admin_headers):
    dataset = dataset_payload()
    client.post("/api/v1/datasets/publish", json=dataset, headers=internal_headers)
    model = model_payload(dataset["dataset_id"])
    assert client.post("/api/v1/models", json=model, headers=internal_headers).status_code == 201

    report = admission_report_payload(model)
    report["decision"] = "pending"
    report_uri = api.object_store.put_bytes(
        "admission/" + model["model_id"] + ".json",
        json.dumps(report).encode("utf-8"),
        "application/json",
    )
    response = client.post(
        "/api/v1/deployments/switch",
        json={
            "model_id": model["model_id"],
            "admission_report_uri": report_uri,
            "admission_policy_version": "admission-v1",
            "operator": "test",
        },
        headers=admin_headers,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "ADMISSION_INVALID"
