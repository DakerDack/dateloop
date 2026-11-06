from .config import Settings
from .labelstudio import LabelStudioClient
from .media import media_url, sign_media_token


class WorkerError(Exception):
    pass


class FeedbackWorker:
    """Push pending feedback into Label Studio via the public REST API."""

    def __init__(self, store, object_store, settings: Settings, client=None):
        self.store = store
        self.object_store = object_store
        self.settings = settings
        self._client = client
        self._owns_client = False

    def _get_client(self):
        if self._client is None:
            if not self.settings.label_studio_api_token:
                raise WorkerError("LABEL_STUDIO_API_TOKEN is missing")
            self._client = LabelStudioClient(
                self.settings.label_studio_url,
                self.settings.label_studio_api_token,
            )
            self._owns_client = True
        return self._client

    def close(self):
        if self._owns_client and self._client is not None:
            self._client.close()
            self._client = None
            self._owns_client = False

    def run_once(self, feedback_id=None, limit=10):
        if feedback_id:
            items = [self.store.get_feedback(feedback_id)]
        elif hasattr(self.store, "claim_due_feedback"):
            items = self.store.claim_due_feedback(limit)
        else:
            items = self.store.list_due_feedback(limit)

        result = {"processed": 0, "converted": 0, "failed": 0}
        items = [item for item in items if item.is_correct is not True]
        if not items:
            return result
        client = self._get_client()
        for feedback in items:
            result["processed"] += 1
            try:
                self._sync(feedback, client)
                result["converted"] += 1
            except Exception:
                result["failed"] += 1
                raise
        return result

    def _sync(self, feedback, client):
        snapshot = self.store.get_snapshot(feedback.snapshot_id)
        sample = self.store.get_sample(feedback.sample_id)
        token = sign_media_token(
            sample.sample_id,
            self.settings.media_signing_secret,
            self.settings.media_token_ttl_sec,
        )
        data = {
            "image": media_url(self.settings.media_base_url, token),
            "feedback_id": feedback.feedback_id,
            "snapshot_id": snapshot.snapshot_id,
            "external_id": feedback.feedback_id,
            "model_id": feedback.model_id,
            "deployment_id": feedback.deployment_id,
            "error_types": list(feedback.error_types),
            "corrected_text": feedback.corrected_text,
        }
        self.store.mark_syncing(feedback.feedback_id)
        try:
            task = client.create_task(self.settings.label_studio_project_id, data)
            task_id = task.get("id")
            if task_id is None:
                raise WorkerError("Label Studio did not return a task id")
            self.store.mark_converted(feedback.feedback_id, task_id)
        except Exception as exc:
            self.store.mark_failed(
                feedback.feedback_id, str(exc), self.settings.worker_max_attempts
            )
            raise
