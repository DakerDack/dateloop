import logging

import httpx
import psycopg
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from minio import Minio
from starlette.exceptions import HTTPException as StarletteHTTPException

from .api import router
from .config import Settings
from .ids import new_id

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dateloop.api")

settings = Settings()

app = FastAPI(
    title="DateLoop API",
    version="0.2.0",
    description="Contract-first online service: C-01 skeleton with mock inference.",
)
app.include_router(router)


@app.on_event("startup")
def _warm_native_inference():
    """Load the native pipeline before serving traffic to avoid a cold first request."""
    if settings.inference_backend != "native":
        return
    try:
        from .api import _get_native_adapter

        _get_native_adapter()
        logger.info("native inference pipeline loaded")
    except Exception:
        logger.exception("native inference pipeline failed to load")


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-ID") or new_id("req_")
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    detail = exc.detail
    if isinstance(detail, dict):
        payload = dict(detail)
    else:
        payload = {"code": "HTTP_ERROR", "message": str(detail)}
    payload.setdefault("details", {})
    payload.setdefault("request_id", getattr(request.state, "request_id", ""))
    return JSONResponse(payload, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        {
            "code": "VALIDATION_ERROR",
            "message": "invalid request",
            "details": {"errors": jsonable_encoder(exc.errors())},
            "request_id": getattr(request.state, "request_id", ""),
        },
        status_code=422,
    )


@app.get("/")
def root():
    return {"service": "dateloop-api", "version": app.version, "docs": "/docs"}


@app.get("/health")
def health():
    return {"status": "ok", "service": "dateloop-api", "version": app.version}


@app.get("/health/ready")
def readiness():
    checks = {}
    required_ok = True

    try:
        with psycopg.connect(settings.database_url, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        checks["database"] = "ok"
    except Exception as exc:  # pragma: no cover - integration path
        checks["database"] = "error: " + str(exc)[:200]
        required_ok = False

    try:
        client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )
        client.list_buckets()
        checks["object_store"] = "ok"
    except Exception as exc:  # pragma: no cover - integration path
        checks["object_store"] = "error: " + str(exc)[:200]
        required_ok = False

    try:
        url = settings.label_studio_url.rstrip("/") + "/health"
        with httpx.Client(timeout=2.0) as client:
            response = client.get(url)
        checks["label_studio"] = (
            "ok" if response.status_code < 500 else "status_" + str(response.status_code)
        )
    except Exception as exc:  # pragma: no cover - integration path
        checks["label_studio"] = "unavailable: " + str(exc)[:200]

    try:
        from .api import store

        checks["model"] = store.active_deployment().model_id
    except Exception:
        checks["model"] = "not_loaded"

    checks["metadata_store"] = "postgres" if settings.store_backend == "postgres" else "memory"
    try:
        from .api import store

        checks["worker"] = store.worker_status(
            max_age_seconds=max(10, settings.worker_interval_sec * 3)
        )
    except Exception:
        checks["worker"] = "unknown"
    checks["persistence"] = (
        "postgres" if settings.store_backend == "postgres" else "none (metadata in memory)"
    )
    checks["inference"] = settings.inference_backend
    if settings.inference_backend == "native":
        try:
            from .api import _get_native_adapter

            _get_native_adapter()
            checks["inference"] = "native:ok"
        except Exception as exc:  # pragma: no cover - integration path
            checks["inference"] = "error: " + str(exc)[:200]
            required_ok = False

    payload = {"status": "ok" if required_ok else "degraded", "checks": checks}
    return JSONResponse(payload, status_code=200 if required_ok else 503)
