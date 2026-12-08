import io
import json

from minio import Minio

from .config import Settings


def _split_uri(uri):
    if not uri.startswith("s3://"):
        raise ValueError("not an s3 uri: " + uri)
    bucket, key = uri[5:].split("/", 1)
    return bucket, key


def _extension(mime):
    return {
        "image/jpeg": "jpg",
        "image/png": "png",
        "image/webp": "webp",
    }.get(mime, "bin")


class MinioObjectStore:
    def __init__(self, settings):
        self.settings = settings
        self.bucket = settings.minio_bucket
        self.client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )

    def ensure_bucket(self):
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def put_bytes(self, key, data, content_type):
        self.ensure_bucket()
        self.client.put_object(
            self.bucket,
            key,
            io.BytesIO(data),
            length=len(data),
            content_type=content_type,
        )
        return "s3://" + self.bucket + "/" + key

    def put_json(self, key, value):
        data = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
        return self.put_bytes(key, data, "application/json")

    def get_bytes(self, uri):
        bucket, key = _split_uri(uri)
        response = self.client.get_object(bucket, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def presigned_get(self, uri, expires_seconds=300):
        bucket, key = _split_uri(uri)
        return self.client.presigned_get_object(
            bucket, key, expires=expires_seconds
        )


class MemoryObjectStore:
    """Test double; same surface as MinioObjectStore."""

    def __init__(self, bucket="dateloop"):
        self.bucket = bucket
        self.objects = {}

    def ensure_bucket(self):
        return None

    def put_bytes(self, key, data, content_type):
        self.objects[key] = (data, content_type)
        return "s3://" + self.bucket + "/" + key

    def put_json(self, key, value):
        data = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
        return self.put_bytes(key, data, "application/json")

    def get_bytes(self, uri):
        bucket, key = _split_uri(uri)
        return self.objects[key][0]

    def presigned_get(self, uri, expires_seconds=300):
        return uri


def image_key(image_sha256, mime):
    return "samples/sha256/" + image_sha256.replace("sha256:", "") + "." + _extension(mime)


def snapshot_key(snapshot_id):
    return "snapshots/" + snapshot_id + "/raw_output.json"


def make_minio_store(settings: Settings):
    return MinioObjectStore(settings)
