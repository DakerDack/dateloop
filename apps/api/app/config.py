from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://dateloop:dateloop_dev_password@postgres:5432/dateloop"
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "dateloop"
    minio_secret_key: str = "dateloop_dev_password"
    minio_secure: bool = False
    minio_bucket: str = "dateloop"

    store_backend: str = "memory"
    admission_policy_path: str = "configs/admission_policy.json"

    # "mock" keeps the demo pipeline; "native" loads B's artifacts through
    # services.inference.adapters.NativeAdapter and fails closed if unavailable.
    inference_backend: str = "mock"
    native_device: str = "cpu"
    native_detector_path: str = ""
    native_recognizer_path: str = ""
    native_pipeline_path: str = ""
    native_paddleocr_source: str = ""
    native_artifact_manifest: str = ""
    native_artifact_manifest_sha256: str = ""

    label_studio_url: str = "http://label-studio:8080"
    label_studio_api_token: str = ""
    label_studio_project_id: int = 1

    media_base_url: str = "http://localhost:8080"
    media_signing_secret: str = "dev-media-secret"
    media_token_ttl_sec: int = 3600

    worker_enabled: bool = False
    worker_interval_sec: int = 3
    worker_max_attempts: int = 5

    internal_api_token: str = "dev-internal-token"
    admin_api_token: str = "dev-admin-token"
