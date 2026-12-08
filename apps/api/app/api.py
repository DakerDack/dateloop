import io
import json
import threading
import time
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image

from .admission import (
    AdmissionPolicyLoadError,
    load_policy,
)
from .config import Settings
from .ids import new_id, sha256_bytes, sha256_text, utcnow
from .media import MediaTokenError, verify_media_token
from .schemas import (
    AdmissionPolicy,
    AdmissionReport,
    Box,
    DatasetVersion,
    Deployment,
    DeploymentEvent,
    Detection,
    Feedback,
    FeedbackCreate,
    FeedbackReceipt,
    FeedbackStats,
    ModelVersion,
    OcrResult,
    ParsedOutput,
    PredictionSnapshot,
    RollbackRequest,
    SwitchRequest,
)
from .postgres_store import PostgresStore
from .storage import image_key, make_minio_store, snapshot_key
from .store import MemoryStore, StoreError
from .worker import FeedbackWorker, WorkerError

settings = Settings()
store = (
    PostgresStore(settings.database_url)
    if settings.store_backend == "postgres"
    else MemoryStore()
)
object_store = make_minio_store(settings)

router = APIRouter(prefix="/api/v1")

_native_adapters = {}
_native_lock = threading.Lock()


def _get_native_adapter(model_id=None):
    """Load each model from its own immutable ``models/<model_id>/`` layout.

    No process-wide weight path is reused across models.  Cached adapters are
    revalidated on every hit; a changed manifest or weight file evicts the
    adapter and fails closed instead of serving stale output.
    """
    model = store.active_model() if model_id is None else store.get_model(model_id)
    key = model.model_id
    cached = _native_adapters.get(key)
    if cached is not None:
        try:
            cached.verify_cached()
        except Exception:
            with _native_lock:
                if _native_adapters.get(key) is cached:
                    _native_adapters.pop(key, None)
            raise
        return cached
    with _native_lock:
        cached = _native_adapters.get(key)
        if cached is not None:
            cached.verify_cached()
            return cached
        from services.inference.adapters import AdapterNotConfigured, NativeAdapter
        from services.inference.adapters.model_paths import resolve_model_layout

        if not settings.native_paddleocr_source:
            raise AdapterNotConfigured(
                "native inference is missing: DATALOOP_NATIVE_PADDLEOCR_SOURCE"
            )
        layout = resolve_model_layout(model, settings.native_models_root)
        adapter = NativeAdapter(
            model,
            layout.artifact_paths,
            device=settings.native_device,
            artifact_manifest_path=layout.manifest_path,
            artifact_manifest_sha256=layout.manifest_sha256,
            pipeline_path=layout.pipeline_path,
            paddleocr_source=settings.native_paddleocr_source,
            cache_revalidate_seconds=settings.native_cache_revalidate_seconds,
        )
        adapter.load()
        _native_adapters[key] = adapter
        return adapter


def _native_adapter_for(deployment):
    """Ensure the loaded adapter belongs to the deployment pointer."""
    from services.inference.adapters import AdapterUnavailable

    adapter = _get_native_adapter(deployment.model_id)
    loaded_model = (adapter.model or {}).get("model_id")
    if loaded_model != deployment.model_id:
        raise AdapterUnavailable(
            "active deployment %s expects %s but adapter has %s"
            % (deployment.deployment_id, deployment.model_id, loaded_model)
        )
    return adapter


def _parsed_from_adapter(result):
    return ParsedOutput(
        detections=[
            Detection(
                box=Box(**item["box"]),
                label=item["label"],
                score=item["score"],
            )
            for item in result.detections
        ],
        ocr=[
            OcrResult(
                box_index=item["box_index"],
                text=item["text"],
                normalized_text=item.get("normalized_text"),
                score=item.get("score"),
            )
            for item in result.ocr
        ],
        normalized_date=result.normalized_date,
        date_format=result.date_format,
        parse_status=result.parse_status,
        warnings=list(result.warnings),
    )

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp"}


def require_internal(authorization: Optional[str] = Header(default=None)):
    if authorization != "Bearer " + settings.internal_api_token:
        raise HTTPException(
            status_code=401,
            detail={"code": "UNAUTHORIZED", "message": "invalid internal token"},
        )


def require_admin(authorization: Optional[str] = Header(default=None)):
    if authorization != "Bearer " + settings.admin_api_token:
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "admin token required"},
        )


def _store_call(fn):
    try:
        return fn()
    except StoreError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
            },
        )


def _infer_mime(content_type, pil_format):
    if content_type in ALLOWED_MIME:
        return content_type
    mapping = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
    return mapping.get((pil_format or "").upper())


@router.post("/predict", response_model=PredictionSnapshot, status_code=201)
async def predict(
    file: Optional[UploadFile] = File(default=None),
    sample_id: Optional[str] = Form(default=None),
    request_id: Optional[str] = Form(default=None),
    _: None = Depends(require_internal),
):
    if file is None and sample_id is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "INPUT_REQUIRED", "message": "provide file or sample_id"},
        )

    image_data = None
    if file is not None:
        image_data = await file.read()
        if not image_data:
            raise HTTPException(
                status_code=422,
                detail={"code": "EMPTY_FILE", "message": "uploaded file is empty"},
            )
        if len(image_data) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=400,
                detail={"code": "FILE_TOO_LARGE", "message": "max upload is 20 MB"},
            )
        try:
            with Image.open(io.BytesIO(image_data)) as image:
                image.verify()
            with Image.open(io.BytesIO(image_data)) as image:
                width, height = image.size
                pil_format = image.format
        except Exception:
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_IMAGE", "message": "cannot decode image"},
            )
        mime = _infer_mime(file.content_type, pil_format)
        if mime is None:
            raise HTTPException(
                status_code=422,
                detail={"code": "UNSUPPORTED_MIME", "message": "use jpeg/png/webp"},
            )
        image_sha256 = sha256_bytes(image_data)
        key = image_key(image_sha256, mime)
        try:
            image_uri = object_store.put_bytes(key, image_data, mime)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={"code": "OBJECT_STORE_UNAVAILABLE", "message": str(exc)[:200]},
            )
        sample = _store_call(
            lambda: store.add_uploaded_sample(
                image_uri, image_sha256, width, height, mime
            )
        )
    else:
        sample = _store_call(lambda: store.get_sample(sample_id))
        try:
            image_data = object_store.get_bytes(sample.image_uri)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={"code": "OBJECT_STORE_UNAVAILABLE", "message": str(exc)[:200]},
            )
        width, height = sample.width, sample.height
        image_sha256 = sample.image_sha256
        image_uri = sample.image_uri

    deployment = _store_call(lambda: store.active_deployment())
    _store_call(lambda: store.active_model())

    started = time.perf_counter()
    if settings.inference_backend == "native":
        try:
            adapter = _native_adapter_for(deployment)
            image = Image.open(io.BytesIO(image_data)).convert("RGB")
            result = adapter.predict(image)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "INFERENCE_UNAVAILABLE",
                    "message": str(exc)[:300],
                },
            )
        parsed = _parsed_from_adapter(result)
        simulated = bool(result.simulated)
        preprocess_version = result.preprocess_version or "native"
        postprocess_version = result.postprocess_version or "native"
    else:
        # Mock pipeline: default until native runtime is configured.
        box = Box(
            x1=width * 0.1,
            y1=height * 0.1,
            x2=width * 0.9,
            y2=height * 0.3,
            label="date_region",
        )
        parsed = ParsedOutput(
            detections=[Detection(box=box, label="date_region", score=0.90)],
            ocr=[
                OcrResult(
                    box_index=0,
                    text="2026.11.04",
                    normalized_text="2026-11-04",
                    score=0.90,
                )
            ],
            normalized_date="2026-11-04",
            date_format="YYYY.MM.DD",
            parse_status="success",
            warnings=[],
        )
        simulated = True
        preprocess_version = "mock-v1"
        postprocess_version = "mock-v1"
    latency_ms = (time.perf_counter() - started) * 1000.0
    snapshot_id = new_id("snap_")
    try:
        raw_output_uri = object_store.put_json(
            snapshot_key(snapshot_id), parsed.model_dump(mode="json")
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "OBJECT_STORE_UNAVAILABLE", "message": str(exc)[:200]},
        )

    snapshot = PredictionSnapshot(
        snapshot_id=snapshot_id,
        request_id=request_id or new_id("req_"),
        sample_id=sample.sample_id,
        deployment_id=deployment.deployment_id,
        model_id=deployment.model_id,
        image_sha256=image_sha256,
        image_uri=image_uri,
        raw_output_uri=raw_output_uri,
        parsed_output=parsed,
        latency_ms=latency_ms,
        preprocess_version=preprocess_version,
        postprocess_version=postprocess_version,
        simulated=simulated,
        created_at=utcnow(),
    )
    return _store_call(lambda: store.add_snapshot(snapshot))


@router.get("/predictions/{snapshot_id}", response_model=PredictionSnapshot)
def get_prediction(snapshot_id: str, _: None = Depends(require_internal)):
    return _store_call(lambda: store.get_snapshot(snapshot_id))


@router.post("/feedback", response_model=FeedbackReceipt, status_code=201)
def create_feedback(
    payload: FeedbackCreate,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _: None = Depends(require_internal),
):
    payload_hash = sha256_text(
        json.dumps(payload.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    )
    feedback = _store_call(
        lambda: store.submit_feedback(payload, idempotency_key, payload_hash)
    )
    return FeedbackReceipt(
        feedback_id=feedback.feedback_id,
        report_count=feedback.report_count,
        status=feedback.status,
        priority=feedback.priority,
    )


@router.get("/feedback/stats", response_model=FeedbackStats)
def feedback_stats(_: None = Depends(require_internal)):
    return _store_call(store.feedback_stats)


@router.get("/feedback/{feedback_id}", response_model=Feedback)
def get_feedback(feedback_id: str, _: None = Depends(require_internal)):
    return _store_call(lambda: store.get_feedback(feedback_id))


@router.post("/datasets/publish", response_model=DatasetVersion, status_code=201)
def publish_dataset(payload: DatasetVersion, _: None = Depends(require_internal)):
    return _store_call(lambda: store.publish_dataset(payload))


@router.get("/datasets", response_model=List[DatasetVersion])
def list_datasets(_: None = Depends(require_internal)):
    return _store_call(store.list_datasets)


@router.get("/datasets/{dataset_id}", response_model=DatasetVersion)
def get_dataset(dataset_id: str, _: None = Depends(require_internal)):
    return _store_call(lambda: store.get_dataset(dataset_id))


@router.post("/models", response_model=ModelVersion, status_code=201)
def register_model(payload: ModelVersion, _: None = Depends(require_internal)):
    for component in payload.components:
        try:
            data = object_store.get_bytes(component.weights_uri)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "MODEL_ARTIFACT_UNAVAILABLE",
                    "message": "cannot read " + component.weights_uri,
                    "details": {"artifact_id": component.artifact_id, "error": str(exc)[:200]},
                },
            )
        actual = sha256_bytes(data)
        if actual != component.weights_sha256:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "MODEL_ARTIFACT_HASH_MISMATCH",
                    "message": "weights SHA256 mismatch",
                    "details": {
                        "artifact_id": component.artifact_id,
                        "expected": component.weights_sha256,
                        "actual": actual,
                    },
                },
            )
    return _store_call(lambda: store.register_model(payload))


@router.get("/models", response_model=List[ModelVersion])
def list_models(_: None = Depends(require_internal)):
    return _store_call(store.list_models)


@router.get("/models/{model_id}", response_model=ModelVersion)
def get_model(model_id: str, _: None = Depends(require_internal)):
    return _store_call(lambda: store.get_model(model_id))


@router.get("/admission/policy", response_model=AdmissionPolicy)
def get_admission_policy(_: None = Depends(require_admin)):
    try:
        return load_policy(settings.admission_policy_path)
    except AdmissionPolicyLoadError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "ADMISSION_POLICY_UNAVAILABLE", "message": str(exc)[:300]},
        )


@router.post("/deployments/switch", response_model=Deployment)
def switch_deployment(payload: SwitchRequest, _: None = Depends(require_admin)):
    try:
        policy = load_policy(settings.admission_policy_path)
    except AdmissionPolicyLoadError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "ADMISSION_POLICY_UNAVAILABLE", "message": str(exc)[:300]},
        )
    if settings.inference_backend == "native" and policy.status == "active":
        try:
            _get_native_adapter(payload.model_id)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "MODEL_RUNTIME_UNAVAILABLE",
                    "message": "target model cannot be loaded: " + str(exc)[:300],
                },
            )
    try:
        raw_report = object_store.get_bytes(payload.admission_report_uri)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "ADMISSION_REPORT_UNAVAILABLE", "message": str(exc)[:200]},
        )
    try:
        report = AdmissionReport.model_validate_json(raw_report)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "ADMISSION_REPORT_INVALID",
                "message": str(exc)[:300],
            },
        )
    return _store_call(
        lambda: store.switch_model(
            payload.model_id,
            payload.operator,
            payload.admission_report_uri,
            payload.admission_policy_version,
            report.model_dump(mode="json"),
            policy,
            reason=payload.reason,
        )
    )


@router.post("/deployments/rollback", response_model=Deployment)
def rollback_deployment(payload: RollbackRequest, _: None = Depends(require_admin)):
    if settings.inference_backend == "native":
        try:
            current = store.active_deployment()
            target_id = payload.target_deployment_id or current.previous_deployment_id
            target = next(
                (
                    deployment
                    for deployment in store.list_deployments()
                    if deployment.deployment_id == target_id
                ),
                None,
            )
            if target is not None:
                _get_native_adapter(target.model_id)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "MODEL_RUNTIME_UNAVAILABLE",
                    "message": "rollback target cannot be loaded: " + str(exc)[:300],
                },
            )
    return _store_call(
        lambda: store.rollback(
            operator=payload.operator,
            reason=payload.reason,
            target_deployment_id=payload.target_deployment_id,
        )
    )


@router.get("/deployments", response_model=List[Deployment])
def list_deployments(_: None = Depends(require_admin)):
    return _store_call(store.list_deployments)


@router.get("/deployments/audit", response_model=List[DeploymentEvent])
def deployment_audit(_: None = Depends(require_admin)):
    return _store_call(store.list_events)


@router.post("/feedback/{feedback_id}/sync", response_model=Feedback)
def sync_feedback(feedback_id: str, _: None = Depends(require_internal)):
    feedback = _store_call(lambda: store.get_feedback(feedback_id))
    if feedback.status == "converted" or feedback.is_correct is True:
        return feedback
    if feedback.status == "rejected":
        raise HTTPException(
            status_code=409,
            detail={"code": "FEEDBACK_REJECTED", "message": "feedback was rejected"},
        )
    worker = FeedbackWorker(store, object_store, settings)
    try:
        worker.run_once(feedback_id)
    except WorkerError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "LABEL_STUDIO_UNAVAILABLE", "message": str(exc)},
        )
    except StoreError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message, "details": exc.details},
        )
    finally:
        worker.close()
    return _store_call(lambda: store.get_feedback(feedback_id))


@router.get("/media/{token}")
def get_media(token: str):
    try:
        sample_id = verify_media_token(token, settings.media_signing_secret)
    except MediaTokenError:
        raise HTTPException(
            status_code=404,
            detail={"code": "MEDIA_TOKEN_INVALID", "message": "invalid or expired media token"},
        )
    sample = _store_call(lambda: store.get_sample(sample_id))
    try:
        data = object_store.get_bytes(sample.image_uri)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "OBJECT_STORE_UNAVAILABLE", "message": str(exc)[:200]},
        )
    return Response(
        content=data,
        media_type=sample.mime,
        headers={"Cache-Control": "private, max-age=300"},
    )
