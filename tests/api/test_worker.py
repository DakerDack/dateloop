import io

import pytest
from PIL import Image

from app import api
from app.config import Settings
from app.media import sign_media_token
from app.worker import FeedbackWorker


def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 32), (255, 255, 255)).save(buffer, format="PNG")
    return buffer.getvalue()


def make_feedback(client, internal_headers):
    snapshot = client.post(
        "/api/v1/predict",
        files={"file": ("sample.png", png_bytes(), "image/png")},
        headers=internal_headers,
    ).json()
    response = client.post(
        "/api/v1/feedback",
        json={
            "snapshot_id": snapshot["snapshot_id"],
            "error_types": ["wrong_character"],
            "corrected_text": "2026-11-04",
            "reporter_pseudo_id": "anon_worker",
        },
        headers={**internal_headers, "Idempotency-Key": "worker-one"},
    )
    assert response.status_code == 201
    return response.json()["feedback_id"]


class FakeLabelStudio:
    def __init__(self):
        self.tasks = []

    def create_task(self, project_id, data):
        self.tasks.append((project_id, data))
        return {"id": 42}

    def close(self):
        return None


class FailingLabelStudio:
    def create_task(self, project_id, data):
        raise RuntimeError("label studio down")

    def close(self):
        return None


def test_signed_media_endpoint(client, internal_headers, settings):
    snapshot = client.post(
        "/api/v1/predict",
        files={"file": ("sample.png", png_bytes(), "image/png")},
        headers=internal_headers,
    ).json()
    sample_id = snapshot["sample_id"]
    token = sign_media_token(sample_id, settings.media_signing_secret, 60)
    response = client.get("/api/v1/media/" + token)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    assert len(response.content) > 0

    assert client.get("/api/v1/media/not-a-token").status_code == 404
    expired = sign_media_token(sample_id, settings.media_signing_secret, -1)
    assert client.get("/api/v1/media/" + expired).status_code == 404


def test_worker_converts_feedback(client, internal_headers, settings):
    feedback_id = make_feedback(client, internal_headers)
    fake = FakeLabelStudio()
    worker = FeedbackWorker(api.store, api.object_store, settings, client=fake)
    result = worker.run_once(feedback_id)
    assert result["converted"] == 1
    assert len(fake.tasks) == 1

    project_id, data = fake.tasks[0]
    assert project_id == settings.label_studio_project_id
    assert data["external_id"] == feedback_id
    assert data["image"].startswith("http://localhost:8080/api/v1/media/")

    feedback = client.get("/api/v1/feedback/" + feedback_id, headers=internal_headers)
    assert feedback.status_code == 200
    assert feedback.json()["status"] == "converted"
    assert feedback.json()["ls_task_id"] == "42"

    stats = client.get("/api/v1/feedback/stats", headers=internal_headers).json()
    assert stats["converted"] == 1

    token = data["image"].rsplit("/", 1)[-1]
    media = client.get("/api/v1/media/" + token)
    assert media.status_code == 200


def test_worker_failure_retries_and_rejects(client, internal_headers, settings):
    feedback_id = make_feedback(client, internal_headers)
    worker = FeedbackWorker(
        api.store,
        api.object_store,
        Settings(worker_max_attempts=1),
        client=FailingLabelStudio(),
    )
    with pytest.raises(RuntimeError):
        worker.run_once(feedback_id)

    feedback = client.get("/api/v1/feedback/" + feedback_id, headers=internal_headers)
    assert feedback.status_code == 200
    assert feedback.json()["status"] == "rejected"
    rtask = api.store.rtasks[feedback_id]
    assert rtask.attempts == 1
    assert "label studio down" in rtask.last_error
    assert rtask.next_retry_at is None
