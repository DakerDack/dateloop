import logging

import httpx
import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from minio import Minio

from .config import Settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dateloop.api")

settings = Settings()
app = FastAPI(
    title="DateLoop API",
    version="0.1.0",
    description="Contract-first online service. Baseline health endpoints only.",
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
        checks["label_studio"] = "ok" if response.status_code < 500 else "status_" + str(response.status_code)
    except Exception as exc:  # pragma: no cover - integration path
        checks["label_studio"] = "unavailable: " + str(exc)[:200]

    checks["model"] = "not_loaded"
    payload = {"status": "ok" if required_ok else "degraded", "checks": checks}
    return JSONResponse(payload, status_code=200 if required_ok else 503)
