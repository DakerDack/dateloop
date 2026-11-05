"""PostgreSQL-backed metadata store.

G1 persistence: objects are stored as JSONB payloads with indexed feedback
state, idempotency keys, and a system_state pointer for the active deployment.
Schema is managed by Alembic (`alembic upgrade head`); this class assumes the
migration has already been applied.
"""

from datetime import datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from .ids import make_dedup_key, new_id, priority_for, utcnow
from .schemas import (
    Component,
    Counts,
    DatasetVersion,
    Deployment,
    DeploymentEvent,
    Feedback,
    FeedbackCreate,
    FeedbackStats,
    Latency,
    ModelVersion,
    Postprocess,
    PredictionSnapshot,
    Preprocess,
    ReannotationTask,
    Sample,
    SourceComposition,
    ValMetrics,
)
from .store import StoreError, ZERO_HASH

NOT_FOUND = {
    "sample": "SAMPLE_NOT_FOUND",
    "snapshot": "SNAPSHOT_NOT_FOUND",
    "feedback": "FEEDBACK_NOT_FOUND",
    "dataset": "DATASET_NOT_FOUND",
    "model": "MODEL_NOT_FOUND",
    "deployment": "DEPLOYMENT_NOT_FOUND",
}


class PostgresStore:
    def __init__(self, database_url):
        self.database_url = database_url
        with self._connect() as conn:
            row = conn.execute("SELECT to_regclass('public.objects')").fetchone()
        if row is None or row[0] is None:
            raise RuntimeError("database schema missing; run alembic upgrade head")
        self._seed_mock()

    def _connect(self):
        return psycopg.connect(self.database_url)

    def _put(self, conn, object_type, object_id, obj):
        conn.execute(
            """
            INSERT INTO objects(object_type, object_id, payload)
            VALUES (%s, %s, %s)
            ON CONFLICT (object_type, object_id)
            DO UPDATE SET payload = EXCLUDED.payload, updated_at = now()
            """,
            (object_type, object_id, Jsonb(obj.model_dump(mode="json"))),
        )

    def _get(self, conn, object_type, object_id, model_cls):
        row = conn.execute(
            "SELECT payload FROM objects WHERE object_type = %s AND object_id = %s",
            (object_type, object_id),
        ).fetchone()
        if row is None:
            raise StoreError(404, NOT_FOUND.get(object_type, "NOT_FOUND"), object_type + " does not exist")
        return model_cls.model_validate(row[0])

    def _list(self, conn, object_type, model_cls):
        rows = conn.execute(
            "SELECT payload FROM objects WHERE object_type = %s ORDER BY created_at ASC",
            (object_type,),
        ).fetchall()
        return [model_cls.model_validate(row[0]) for row in rows]

    def _state_get(self, conn, key):
        row = conn.execute("SELECT value FROM system_state WHERE key = %s", (key,)).fetchone()
        return row[0] if row else None

    def _state_set(self, conn, key, value):
        conn.execute(
            """
            INSERT INTO system_state(key, value) VALUES (%s, %s)
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
            """,
            (key, value),
        )

    def _seed_mock(self):
        with self._connect() as conn:
            if self._state_get(conn, "active_deployment_id"):
                return
            now = utcnow()
            dataset = DatasetVersion(
                dataset_id=new_id("ds_"),
                parent_dataset_id=None,
                manifest_uri="s3://dateloop/datasets/mock/manifest.json",
                manifest_sha256=ZERO_HASH,
                counts=Counts(total=0, train=0, val=0, locked_test=0, candidate_pool=0),
                source_composition=SourceComposition(
                    initial_self_capture=0,
                    public_dataset=0,
                    online_feedback=0,
                    synthetic=0,
                ),
                split_policy_version="mock-v1",
                label_config_version="mock-v1",
                frozen=True,
                created_by="C-mock",
                created_at=now,
                notes="mock baseline; replace at G1",
            )
            model = ModelVersion(
                model_id=new_id("mdl_"),
                dataset_id=dataset.dataset_id,
                config_uri="s3://dateloop/models/mock/config.json",
                config_hash=ZERO_HASH,
                git_commit="0000000",
                components=[
                    Component(
                        artifact_id=new_id("art_"),
                        role="detector",
                        weights_uri="s3://dateloop/models/mock/detector.pt",
                        weights_sha256=ZERO_HASH,
                        framework="ultralytics",
                        artifact_format="pt",
                        runtime="ultralytics",
                        version="mock-yolov8n",
                        input_shape=[640, 640],
                        preprocess=Preprocess(
                            version="mock-det-pp-v1",
                            color_space="RGB",
                            resize_mode="letterbox",
                            pad_value=0,
                        ),
                        postprocess=Postprocess(
                            version="mock-det-post-v1",
                            decode="yolo",
                            coordinate_mapping="letterbox_to_original",
                        ),
                    ),
                    Component(
                        artifact_id=new_id("art_"),
                        role="recognizer",
                        weights_uri="s3://dateloop/models/mock/ocr_rec.pdparams",
                        weights_sha256=ZERO_HASH,
                        framework="paddleocr",
                        artifact_format="pdparams",
                        runtime="paddleocr",
                        version="mock-ppocr-rec",
                        input_shape=[3, 48, 320],
                        preprocess=Preprocess(
                            version="mock-ocr-pp-v1",
                            color_space="BGR",
                            resize_mode="RecResizeImg",
                            pad_value=None,
                        ),
                        postprocess=Postprocess(
                            version="mock-ocr-post-v1",
                            decode="ctc",
                            coordinate_mapping="none",
                        ),
                    ),
                ],
                pipeline_version="mock-v0",
                val_metrics=ValMetrics(
                    sample_count=0,
                    eval_dataset_id=dataset.dataset_id,
                    eval_split="val",
                    detection=None,
                    ocr=None,
                    e2e=None,
                ),
                latency_ms=Latency(p50_ms=0.0, p95_ms=0.0, device="cpu"),
                size_bytes=0,
                status="candidate",
                created_by="C-mock",
                eval_script_commit="0000000",
                environment_lock_uri="s3://dateloop/models/mock/environment.lock",
                created_at=now,
            )
            deployment = Deployment(
                deployment_id=new_id("dep_"),
                model_id=model.model_id,
                status="active",
                previous_deployment_id=None,
                admission_report_uri=None,
                admission_policy_version=None,
                traffic_ratio=100,
                activated_at=now,
                operator="C-mock",
                reason="mock baseline; replace at G1",
                created_at=now,
            )
            self._put(conn, "dataset", dataset.dataset_id, dataset)
            self._put(conn, "model", model.model_id, model)
            self._put(conn, "deployment", deployment.deployment_id, deployment)
            self._state_set(conn, "active_deployment_id", deployment.deployment_id)
            conn.commit()

    def active_deployment(self):
        with self._connect() as conn:
            deployment_id = self._state_get(conn, "active_deployment_id")
            if not deployment_id:
                raise StoreError(503, "NO_ACTIVE_DEPLOYMENT", "no active model deployment")
            deployment = self._get(conn, "deployment", deployment_id, Deployment)
            if deployment.status != "active":
                raise StoreError(503, "NO_ACTIVE_DEPLOYMENT", "no active model deployment")
            return deployment

    def active_model(self):
        deployment = self.active_deployment()
        with self._connect() as conn:
            return self._get(conn, "model", deployment.model_id, ModelVersion)

    def add_uploaded_sample(self, image_uri, image_sha256, width, height, mime):
        sample = Sample(
            sample_id=new_id("smp_"),
            image_uri=image_uri,
            image_sha256=image_sha256,
            width=width,
            height=height,
            mime=mime,
            source="online_feedback",
            split="candidate_pool",
            privacy_flags=[],
            created_at=utcnow(),
        )
        with self._connect() as conn:
            self._put(conn, "sample", sample.sample_id, sample)
            conn.commit()
        return sample

    def get_sample(self, sample_id):
        with self._connect() as conn:
            return self._get(conn, "sample", sample_id, Sample)

    def add_snapshot(self, snapshot):
        with self._connect() as conn:
            self._put(conn, "snapshot", snapshot.snapshot_id, snapshot)
            conn.commit()
        return snapshot

    def get_snapshot(self, snapshot_id):
        with self._connect() as conn:
            return self._get(conn, "snapshot", snapshot_id, PredictionSnapshot)

    def submit_feedback(self, payload: FeedbackCreate, idempotency_key, payload_hash):
        with self._connect() as conn, conn.transaction():
            row = conn.execute(
                "SELECT payload_hash, feedback_id FROM idempotency WHERE key = %s",
                (idempotency_key,),
            ).fetchone()
            if row is not None:
                if row[0] != payload_hash:
                    raise StoreError(
                        409,
                        "IDEMPOTENCY_CONFLICT",
                        "Idempotency-Key was reused with a different payload",
                    )
                return self._get(conn, "feedback", row[1], Feedback)

            snapshot = self._get(conn, "snapshot", payload.snapshot_id, PredictionSnapshot)
            if snapshot.sample_id is None:
                raise StoreError(409, "SNAPSHOT_WITHOUT_SAMPLE", "snapshot has no sample_id")
            error_types = list(payload.error_types)
            dedup_key = make_dedup_key(
                snapshot.image_sha256,
                snapshot.deployment_id,
                snapshot.model_id,
                error_types,
                payload.corrected_text,
            )
            row = conn.execute(
                "SELECT feedback_id FROM feedback_index WHERE dedup_key = %s",
                (dedup_key,),
            ).fetchone()
            if row is not None:
                existing = self._get(conn, "feedback", row[0], Feedback)
                existing.report_count += 1
                existing.priority = priority_for(existing.error_types, existing.report_count)
                existing.updated_at = utcnow()
                self._put(conn, "feedback", existing.feedback_id, existing)
                conn.execute(
                    "UPDATE feedback_index SET priority = %s, updated_at = now() WHERE feedback_id = %s",
                    (existing.priority, existing.feedback_id),
                )
                conn.execute(
                    "INSERT INTO idempotency(key, payload_hash, feedback_id) VALUES (%s, %s, %s)",
                    (idempotency_key, payload_hash, existing.feedback_id),
                )
                return existing

            now = utcnow()
            feedback = Feedback(
                feedback_id=new_id("fb_"),
                snapshot_id=snapshot.snapshot_id,
                sample_id=snapshot.sample_id,
                image_sha256=snapshot.image_sha256,
                model_id=snapshot.model_id,
                deployment_id=snapshot.deployment_id,
                error_types=error_types,
                corrected_text=payload.corrected_text,
                corrected_boxes=payload.corrected_boxes,
                comment=payload.comment,
                reporter_pseudo_id=payload.reporter_pseudo_id,
                report_count=1,
                dedup_key=dedup_key,
                priority=priority_for(error_types, 1),
                status="pending",
                ls_task_id=None,
                created_at=now,
                updated_at=now,
            )
            rtask = ReannotationTask(
                task_link_id=new_id("rtask_"),
                feedback_id=feedback.feedback_id,
                ls_project_id="local",
                ls_task_id=None,
                external_id=feedback.feedback_id,
                sync_status="pending",
                attempts=0,
                created_at=now,
                synced_at=None,
            )
            self._put(conn, "feedback", feedback.feedback_id, feedback)
            self._put(conn, "rtask", rtask.task_link_id, rtask)
            conn.execute(
                """
                INSERT INTO feedback_index(feedback_id, dedup_key, status, priority, next_retry_at, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (feedback.feedback_id, dedup_key, "pending", feedback.priority, None, now, now),
            )
            conn.execute(
                "INSERT INTO idempotency(key, payload_hash, feedback_id) VALUES (%s, %s, %s)",
                (idempotency_key, payload_hash, feedback.feedback_id),
            )
            return feedback

    def get_feedback(self, feedback_id):
        with self._connect() as conn:
            return self._get(conn, "feedback", feedback_id, Feedback)

    def _rtask_for(self, conn, feedback_id):
        rows = conn.execute(
            "SELECT payload FROM objects WHERE object_type = 'rtask' ORDER BY created_at DESC"
        ).fetchall()
        for row in rows:
            rtask = ReannotationTask.model_validate(row[0])
            if rtask.feedback_id == feedback_id:
                return rtask
        raise StoreError(404, "RTASK_NOT_FOUND", "reannotation task does not exist")

    def feedback_stats(self):
        with self._connect() as conn:
            items = self._list(conn, "feedback", Feedback)
        from collections import Counter

        status_counts = Counter(item.status for item in items)
        by_error = Counter()
        for item in items:
            for error_type in item.error_types:
                by_error[error_type] += 1
        priorities = [item.priority for item in items]
        return FeedbackStats(
            pending=status_counts.get("pending", 0),
            syncing=status_counts.get("syncing", 0),
            converted=status_counts.get("converted", 0),
            failed=status_counts.get("failed", 0),
            rejected=status_counts.get("rejected", 0),
            by_error_type=dict(by_error),
            avg_priority=(sum(priorities) / len(priorities)) if priorities else 0.0,
        )

    def list_due_feedback(self, limit=10):
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT feedback_id FROM feedback_index
                WHERE status IN ('pending', 'failed')
                  AND (next_retry_at IS NULL OR next_retry_at <= now())
                ORDER BY priority DESC, created_at ASC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
            return [self._get(conn, "feedback", row[0], Feedback) for row in rows]

    def claim_due_feedback(self, limit=10):
        """Atomically claim due feedback for the standalone worker.

        FOR UPDATE SKIP LOCKED allows more than one worker without duplicates.
        """
        with self._connect() as conn, conn.transaction():
            rows = conn.execute(
                """
                WITH due AS (
                    SELECT feedback_id FROM feedback_index
                    WHERE status IN ('pending', 'failed')
                      AND (next_retry_at IS NULL OR next_retry_at <= now())
                    ORDER BY priority DESC, created_at ASC
                    LIMIT %s
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE feedback_index
                SET status = 'syncing', updated_at = now()
                WHERE feedback_id IN (SELECT feedback_id FROM due)
                RETURNING feedback_id
                """,
                (limit,),
            ).fetchall()
            return [self._get(conn, "feedback", row[0], Feedback) for row in rows]

    def worker_heartbeat(self):
        with self._connect() as conn:
            self._state_set(conn, "worker_heartbeat", utcnow().isoformat())
            conn.commit()

    def worker_status(self, max_age_seconds=30):
        with self._connect() as conn:
            value = self._state_get(conn, "worker_heartbeat")
        if not value:
            return "unknown"
        try:
            timestamp = datetime.fromisoformat(value)
        except ValueError:
            return "unknown"
        age = (utcnow() - timestamp).total_seconds()
        return "ok" if age <= max_age_seconds else "stale"

    def mark_syncing(self, feedback_id):
        with self._connect() as conn, conn.transaction():
            feedback = self._get(conn, "feedback", feedback_id, Feedback)
            feedback.status = "syncing"
            feedback.updated_at = utcnow()
            self._put(conn, "feedback", feedback_id, feedback)
            conn.execute(
                "UPDATE feedback_index SET status = 'syncing', updated_at = now() WHERE feedback_id = %s",
                (feedback_id,),
            )
            return feedback

    def mark_converted(self, feedback_id, ls_task_id):
        with self._connect() as conn, conn.transaction():
            now = utcnow()
            feedback = self._get(conn, "feedback", feedback_id, Feedback)
            feedback.status = "converted"
            feedback.ls_task_id = str(ls_task_id)
            feedback.updated_at = now
            self._put(conn, "feedback", feedback_id, feedback)
            rtask = self._rtask_for(conn, feedback_id)
            rtask.ls_task_id = str(ls_task_id)
            rtask.sync_status = "synced"
            rtask.attempts += 1
            rtask.last_error = None
            rtask.next_retry_at = None
            rtask.synced_at = now
            self._put(conn, "rtask", rtask.task_link_id, rtask)
            conn.execute(
                "UPDATE feedback_index SET status = 'converted', next_retry_at = NULL, updated_at = now() WHERE feedback_id = %s",
                (feedback_id,),
            )
            return feedback

    def mark_failed(self, feedback_id, error, max_attempts=5):
        with self._connect() as conn, conn.transaction():
            now = utcnow()
            feedback = self._get(conn, "feedback", feedback_id, Feedback)
            rtask = self._rtask_for(conn, feedback_id)
            rtask.attempts += 1
            rtask.sync_status = "failed"
            rtask.last_error = str(error)[:500]
            if rtask.attempts >= max_attempts:
                feedback.status = "rejected"
                rtask.next_retry_at = None
            else:
                feedback.status = "failed"
                delay = min(60, 5 * (2 ** (rtask.attempts - 1)))
                rtask.next_retry_at = now + timedelta(seconds=delay)
            feedback.updated_at = now
            self._put(conn, "feedback", feedback_id, feedback)
            self._put(conn, "rtask", rtask.task_link_id, rtask)
            conn.execute(
                """
                UPDATE feedback_index
                SET status = %s, next_retry_at = %s, updated_at = now()
                WHERE feedback_id = %s
                """,
                (feedback.status, rtask.next_retry_at, feedback_id),
            )
            return feedback

    def publish_dataset(self, version):
        with self._connect() as conn, conn.transaction():
            row = conn.execute(
                "SELECT 1 FROM objects WHERE object_type = 'dataset' AND object_id = %s",
                (version.dataset_id,),
            ).fetchone()
            if row is not None:
                raise StoreError(409, "DATASET_EXISTS", "dataset_id already exists")
            self._put(conn, "dataset", version.dataset_id, version)
            return version

    def list_datasets(self):
        with self._connect() as conn:
            return self._list(conn, "dataset", DatasetVersion)

    def get_dataset(self, dataset_id):
        with self._connect() as conn:
            return self._get(conn, "dataset", dataset_id, DatasetVersion)

    def register_model(self, model):
        with self._connect() as conn, conn.transaction():
            row = conn.execute(
                "SELECT 1 FROM objects WHERE object_type = 'dataset' AND object_id = %s",
                (model.dataset_id,),
            ).fetchone()
            if row is None:
                raise StoreError(404, "DATASET_NOT_FOUND", "model references missing dataset")
            row = conn.execute(
                "SELECT 1 FROM objects WHERE object_type = 'model' AND object_id = %s",
                (model.model_id,),
            ).fetchone()
            if row is not None:
                raise StoreError(409, "MODEL_EXISTS", "model_id already exists")
            self._put(conn, "model", model.model_id, model)
            return model

    def list_models(self):
        with self._connect() as conn:
            return self._list(conn, "model", ModelVersion)

    def get_model(self, model_id):
        with self._connect() as conn:
            return self._get(conn, "model", model_id, ModelVersion)

    def _validate_admission(self, model, model_id, admission_report_uri, admission_policy_version, report):
        val = model.val_metrics
        if val.sample_count < 1:
            raise StoreError(409, "ADMISSION_INVALID", "val sample_count must be > 0")
        if val.detection is None or val.detection.mAP50 is None:
            raise StoreError(409, "ADMISSION_INVALID", "val detection mAP50 is required")
        if val.ocr is None or val.ocr.exact_match is None or val.ocr.cer is None:
            raise StoreError(409, "ADMISSION_INVALID", "val OCR exact_match/cer are required")
        if not admission_report_uri or not admission_policy_version:
            raise StoreError(409, "ADMISSION_INVALID", "admission report and policy version are required")
        report = report or {}
        if report.get("decision") != "passed":
            raise StoreError(409, "ADMISSION_INVALID", "admission decision must be passed")
        if report.get("policy_version") != admission_policy_version:
            raise StoreError(409, "ADMISSION_INVALID", "admission policy version mismatch")
        if report.get("model_id") != model_id:
            raise StoreError(409, "ADMISSION_INVALID", "admission report model_id mismatch")
        if report.get("dataset_id") != model.dataset_id:
            raise StoreError(409, "ADMISSION_INVALID", "admission report dataset_id mismatch")
        metrics = report.get("metrics") or {}
        if metrics.get("eval_split") != "val":
            raise StoreError(409, "ADMISSION_INVALID", "admission metrics must use eval_split=val")
        if int(metrics.get("sample_count", 0)) < 1:
            raise StoreError(409, "ADMISSION_INVALID", "admission sample_count must be > 0")
        detection = metrics.get("detection") or {}
        if detection.get("mAP50") is None:
            raise StoreError(409, "ADMISSION_INVALID", "admission detection.mAP50 missing")
        ocr = metrics.get("ocr") or {}
        if ocr.get("exact_match") is None or ocr.get("cer") is None:
            raise StoreError(409, "ADMISSION_INVALID", "admission OCR metrics missing")
        expected = {c.artifact_id: c.weights_sha256 for c in model.components}
        reported = {
            item.get("artifact_id"): item.get("weights_sha256")
            for item in (report.get("component_weights") or [])
        }
        if reported != expected:
            raise StoreError(409, "ADMISSION_INVALID", "admission component weights mismatch")

    def switch_model(
        self,
        model_id,
        operator,
        admission_report_uri,
        admission_policy_version,
        admission_report,
        reason=None,
    ):
        with self._connect() as conn, conn.transaction():
            model = self._get(conn, "model", model_id, ModelVersion)
            if model.status not in ("candidate", "registered"):
                raise StoreError(409, "MODEL_NOT_CANDIDATE", "model is not a candidate/registered version")
            self._validate_admission(
                model, model_id, admission_report_uri, admission_policy_version, admission_report
            )
            active_id = self._state_get(conn, "active_deployment_id")
            if not active_id:
                raise StoreError(503, "NO_ACTIVE_DEPLOYMENT", "no active model deployment")
            current = self._get(conn, "deployment", active_id, Deployment)
            now = utcnow()
            deployment = Deployment(
                deployment_id=new_id("dep_"),
                model_id=model_id,
                status="active",
                previous_deployment_id=current.deployment_id,
                admission_report_uri=admission_report_uri,
                admission_policy_version=admission_policy_version,
                traffic_ratio=100,
                activated_at=now,
                operator=operator,
                reason=reason,
                created_at=now,
            )
            current.status = "retired"
            self._put(conn, "deployment", current.deployment_id, current)
            self._put(conn, "deployment", deployment.deployment_id, deployment)
            self._state_set(conn, "active_deployment_id", deployment.deployment_id)
            model.status = "registered"
            self._put(conn, "model", model.model_id, model)
            event = DeploymentEvent(
                event_id=new_id("evt_"),
                deployment_id=deployment.deployment_id,
                event_type="switch",
                from_model_id=current.model_id,
                to_model_id=model_id,
                operator=operator,
                reason=reason,
                result="success",
                created_at=now,
            )
            self._put(conn, "deployment_event", event.event_id, event)
            return deployment

    def rollback(self, operator, reason=None, target_deployment_id=None):
        with self._connect() as conn, conn.transaction():
            active_id = self._state_get(conn, "active_deployment_id")
            if not active_id:
                raise StoreError(503, "NO_ACTIVE_DEPLOYMENT", "no active model deployment")
            current = self._get(conn, "deployment", active_id, Deployment)
            target_id = target_deployment_id or current.previous_deployment_id
            if not target_id:
                raise StoreError(409, "NO_ROLLBACK_TARGET", "no previous deployment to roll back to")
            target = self._get(conn, "deployment", target_id, Deployment)
            now = utcnow()
            current.status = "rolled_back"
            target.status = "active"
            target.activated_at = now
            self._put(conn, "deployment", current.deployment_id, current)
            self._put(conn, "deployment", target.deployment_id, target)
            self._state_set(conn, "active_deployment_id", target.deployment_id)
            event = DeploymentEvent(
                event_id=new_id("evt_"),
                deployment_id=target.deployment_id,
                event_type="rollback",
                from_model_id=current.model_id,
                to_model_id=target.model_id,
                operator=operator,
                reason=reason,
                result="success",
                created_at=now,
            )
            self._put(conn, "deployment_event", event.event_id, event)
            return target

    def list_deployments(self):
        with self._connect() as conn:
            return self._list(conn, "deployment", Deployment)

    def list_events(self):
        with self._connect() as conn:
            return self._list(conn, "deployment_event", DeploymentEvent)
