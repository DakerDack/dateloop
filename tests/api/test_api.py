import io
from datetime import datetime, timezone

from PIL import Image

from app.ids import new_id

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


def model_payload(dataset_id):
    return {
        "schema_version": "v1",
        "model_id": new_id("mdl_"),
        "dataset_id": dataset_id,
        "config_uri": "s3://dateloop/models/test/config.json",
        "config_hash": SHA,
        "git_commit": "abcdef1",
        "components": [
            {
                "artifact_id": new_id("art_"),
                "role": "detector",
                "weights_uri": "s3://dateloop/models/test/detector.onnx",
                "weights_sha256": SHA,
                "framework": "onnx",
                "version": "test",
            },
            {
                "artifact_id": new_id("art_"),
                "role": "recognizer",
                "weights_uri": "s3://dateloop/models/test/recognizer.onnx",
                "weights_sha256": SHA,
                "framework": "onnx",
                "version": "test",
            },
        ],
        "input_size": [640, 640],
        "preprocess_version": "pp-v1",
        "postprocess_version": "post-v1",
        "val_metrics": {
            "mAP50": 0.5,
            "ocr_exact": 0.5,
            "cer": 0.1,
            "e2e_accuracy": 0.5,
            "sample_count": 1,
            "eval_dataset_id": dataset_id,
            "eval_split": "val",
        },
        "test_metrics": None,
        "latency_ms": {"p50_ms": 10.0, "p95_ms": 20.0, "device": "cpu"},
        "size_bytes": 1024,
        "optimization": None,
        "eval_script_commit": "abcdef1",
        "environment_lock_uri": "s3://dateloop/models/test/environment.lock",
        "status": "candidate",
        "created_by": "B",
        "created_at": now(),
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

    switched = client.post(
        "/api/v1/deployments/switch",
        json={"model_id": model["model_id"], "operator": "test", "reason": "test"},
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
