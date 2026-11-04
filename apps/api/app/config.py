from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://dateloop:dateloop_dev_password@postgres:5432/dateloop"
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "dateloop"
    minio_secret_key: str = "dateloop_dev_password"
    minio_secure: bool = False
    minio_bucket: str = "dateloop"

    label_studio_url: str = "http://label-studio:8080"
    label_studio_api_token: str = ""

    internal_api_token: str = "dev-internal-token"
    admin_api_token: str = "dev-admin-token"
