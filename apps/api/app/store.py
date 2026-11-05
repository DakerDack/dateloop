import threading
from collections import Counter
from datetime import timedelta

from .ids import (
    make_dedup_key,
    new_id,
    priority_for,
    utcnow,
)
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
    OcrMetrics,
    Postprocess,
    PredictionSnapshot,
    Preprocess,
    ReannotationTask,
    Sample,
    SourceComposition,
    ValMetrics,
)


class StoreError(Exception):
    def __init__(self, status_code, code, message, details=None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


ZERO_HASH = "sha256:" + ("0" * 64)


class MemoryStore:
    """Contract-shaped in-memory store for C-01.

    G1 replaces the metadata side with PostgreSQL. MinIO already stores
    image bytes; this store keeps metadata and state machines in memory.
    """

    def __init__(self):
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        with self.lock:
            self.samples = {}
            self.annotations = {}
            self.datasets = {}
            self.models = {}
            self.snapshots = {}
            self.feedback = {}
            self.feedback_by_dedup = {}
            self.idempotency = {}
            self.rtasks = {}
            self.deployments = {}
            self.events = []
            self.active_deployment_id = None
            self.seed_mock()

    def seed_mock(self):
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
        self.datasets[dataset.dataset_id] = dataset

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
        self.models[model.model_id] = model

        deployment = Deployment(
            deployment_id=new_id("dep_"),
            model_id=model.model_id,
            status="active",
            previous_deployment_id=None,
            admission_report_uri=None,
            traffic_ratio=100,
            activated_at=now,
            operator="C-mock",
            reason="mock baseline; replace at G1",
            created_at=now,
        )
        self.deployments[deployment.deployment_id] = deployment
        self.active_deployment_id = deployment.deployment_id

    def active_deployment(self):
        with self.lock:
            deployment = self.deployments.get(self.active_deployment_id)
            if deployment is None or deployment.status != "active":
                raise StoreError(503, "NO_ACTIVE_DEPLOYMENT", "no active model deployment")
            return deployment

    def active_model(self):
        deployment = self.active_deployment()
        model = self.models.get(deployment.model_id)
        if model is None:
            raise StoreError(503, "MODEL_MISSING", "active deployment references missing model")
        return model

    def add_uploaded_sample(self, image_uri, image_sha256, width, height, mime):
        with self.lock:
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
            self.samples[sample.sample_id] = sample
            return sample

    def get_sample(self, sample_id):
        sample = self.samples.get(sample_id)
        if sample is None:
            raise StoreError(404, "SAMPLE_NOT_FOUND", "sample does not exist")
        return sample

    def add_snapshot(self, snapshot: PredictionSnapshot):
        with self.lock:
            if snapshot.snapshot_id in self.snapshots:
                raise StoreError(409, "SNAPSHOT_EXISTS", "snapshot already exists")
            self.snapshots[snapshot.snapshot_id] = snapshot
            return snapshot

    def get_snapshot(self, snapshot_id):
        snapshot = self.snapshots.get(snapshot_id)
        if snapshot is None:
            raise StoreError(404, "SNAPSHOT_NOT_FOUND", "snapshot does not exist")
        return snapshot

    def submit_feedback(self, payload: FeedbackCreate, idempotency_key, payload_hash):
        with self.lock:
            existing_key = self.idempotency.get(idempotency_key)
            if existing_key is not None:
                if existing_key["payload_hash"] != payload_hash:
                    raise StoreError(
                        409,
                        "IDEMPOTENCY_CONFLICT",
                        "Idempotency-Key was reused with a different payload",
                    )
                return self.feedback[existing_key["feedback_id"]]

            snapshot = self.get_snapshot(payload.snapshot_id)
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
            existing_id = self.feedback_by_dedup.get(dedup_key)
            if existing_id is not None:
                existing = self.feedback[existing_id]
                existing.report_count += 1
                existing.priority = priority_for(existing.error_types, existing.report_count)
                existing.updated_at = utcnow()
                self.idempotency[idempotency_key] = {
                    "payload_hash": payload_hash,
                    "feedback_id": existing_id,
                }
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
            self.feedback[feedback.feedback_id] = feedback
            self.feedback_by_dedup[dedup_key] = feedback.feedback_id
            self.idempotency[idempotency_key] = {
                "payload_hash": payload_hash,
                "feedback_id": feedback.feedback_id,
            }
            self.rtasks[feedback.feedback_id] = ReannotationTask(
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
            return feedback

    def get_feedback(self, feedback_id):
        feedback = self.feedback.get(feedback_id)
        if feedback is None:
            raise StoreError(404, "FEEDBACK_NOT_FOUND", "feedback does not exist")
        return feedback

    def feedback_stats(self):
        with self.lock:
            status_counts = Counter(f.status for f in self.feedback.values())
            by_error = Counter()
            for feedback in self.feedback.values():
                for error_type in feedback.error_types:
                    by_error[error_type] += 1
            priorities = [f.priority for f in self.feedback.values()]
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
        now = utcnow()
        with self.lock:
            due = []
            for feedback in self.feedback.values():
                if feedback.status not in ("pending", "failed"):
                    continue
                rtask = self.rtasks.get(feedback.feedback_id)
                if rtask is not None and rtask.next_retry_at is not None:
                    if rtask.next_retry_at > now:
                        continue
                due.append(feedback)
            due.sort(key=lambda item: (-item.priority, item.created_at))
            return due[:limit]

    def mark_syncing(self, feedback_id):
        with self.lock:
            feedback = self.get_feedback(feedback_id)
            feedback.status = "syncing"
            feedback.updated_at = utcnow()
            self.feedback[feedback_id] = feedback
            return feedback

    def mark_converted(self, feedback_id, ls_task_id):
        with self.lock:
            now = utcnow()
            feedback = self.get_feedback(feedback_id)
            feedback.status = "converted"
            feedback.ls_task_id = str(ls_task_id)
            feedback.updated_at = now
            self.feedback[feedback_id] = feedback
            rtask = self.rtasks.get(feedback_id)
            if rtask is not None:
                rtask.ls_task_id = str(ls_task_id)
                rtask.sync_status = "synced"
                rtask.attempts += 1
                rtask.last_error = None
                rtask.next_retry_at = None
                rtask.synced_at = now
                self.rtasks[feedback_id] = rtask
            return feedback

    def mark_failed(self, feedback_id, error, max_attempts=5):
        with self.lock:
            now = utcnow()
            feedback = self.get_feedback(feedback_id)
            feedback.updated_at = now
            feedback.ls_task_id = None
            rtask = self.rtasks.get(feedback_id)
            attempts = 1
            if rtask is not None:
                rtask.attempts += 1
                attempts = rtask.attempts
                rtask.sync_status = "failed"
                rtask.last_error = str(error)[:500]
                if attempts >= max_attempts:
                    rtask.next_retry_at = None
                else:
                    delay = min(60, 5 * (2 ** (attempts - 1)))
                    rtask.next_retry_at = now + timedelta(seconds=delay)
                self.rtasks[feedback_id] = rtask
            feedback.status = "rejected" if attempts >= max_attempts else "failed"
            self.feedback[feedback_id] = feedback
            return feedback

    def publish_dataset(self, version: DatasetVersion):
        with self.lock:
            if version.dataset_id in self.datasets:
                raise StoreError(409, "DATASET_EXISTS", "dataset_id already exists")
            self.datasets[version.dataset_id] = version
            return version

    def list_datasets(self):
        with self.lock:
            return list(self.datasets.values())

    def get_dataset(self, dataset_id):
        dataset = self.datasets.get(dataset_id)
        if dataset is None:
            raise StoreError(404, "DATASET_NOT_FOUND", "dataset does not exist")
        return dataset

    def register_model(self, model: ModelVersion):
        with self.lock:
            if model.dataset_id not in self.datasets:
                raise StoreError(404, "DATASET_NOT_FOUND", "model references missing dataset")
            if model.model_id in self.models:
                raise StoreError(409, "MODEL_EXISTS", "model_id already exists")
            self.models[model.model_id] = model
            return model

    def list_models(self):
        with self.lock:
            return list(self.models.values())

    def get_model(self, model_id):
        model = self.models.get(model_id)
        if model is None:
            raise StoreError(404, "MODEL_NOT_FOUND", "model does not exist")
        return model

    def switch_model(
        self,
        model_id,
        operator,
        admission_report_uri,
        admission_policy_version,
        admission_report,
        reason=None,
    ):
        with self.lock:
            model = self.get_model(model_id)
            if model.status not in ("candidate", "registered"):
                raise StoreError(409, "MODEL_NOT_CANDIDATE", "model is not a candidate/registered version")

            val = model.val_metrics
            if val.sample_count < 1:
                raise StoreError(409, "ADMISSION_INVALID", "val sample_count must be > 0")
            if val.detection is None or val.detection.mAP50 is None:
                raise StoreError(409, "ADMISSION_INVALID", "val detection mAP50 is required")
            if val.ocr is None or val.ocr.exact_match is None or val.ocr.cer is None:
                raise StoreError(409, "ADMISSION_INVALID", "val OCR exact_match/cer are required")
            if not admission_report_uri or not admission_policy_version:
                raise StoreError(409, "ADMISSION_INVALID", "admission report and policy version are required")

            report = admission_report or {}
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

            current = self.active_deployment()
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
            self.deployments[current.deployment_id] = current
            self.deployments[deployment.deployment_id] = deployment
            self.active_deployment_id = deployment.deployment_id
            model.status = "registered"
            self.models[model_id] = model
            self.events.append(
                DeploymentEvent(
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
            )
            return deployment

    def rollback(self, operator, reason=None, target_deployment_id=None):
        with self.lock:
            current = self.active_deployment()
            target_id = target_deployment_id or current.previous_deployment_id
            if not target_id:
                raise StoreError(409, "NO_ROLLBACK_TARGET", "no previous deployment to roll back to")
            target = self.deployments.get(target_id)
            if target is None:
                raise StoreError(404, "DEPLOYMENT_NOT_FOUND", "target deployment does not exist")
            now = utcnow()
            current.status = "rolled_back"
            target.status = "active"
            target.activated_at = now
            self.deployments[current.deployment_id] = current
            self.deployments[target.deployment_id] = target
            self.active_deployment_id = target.deployment_id
            self.events.append(
                DeploymentEvent(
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
            )
            return target

    def list_deployments(self):
        with self.lock:
            return list(self.deployments.values())

    def list_events(self):
        with self.lock:
            return list(self.events)

    def worker_heartbeat(self):
        return None

    def worker_status(self, max_age_seconds=30):
        return "disabled"
