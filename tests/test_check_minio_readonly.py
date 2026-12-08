"""Synthetic-only tests of the B MinIO HTTPS reader (no private network)."""

import hashlib
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.model_evolution import check_minio_readonly as mod  # noqa: E402


class Response(io.BytesIO):
    def __init__(self, payload):
        super().__init__(payload)
        self.released = False

    def release_conn(self):
        self.released = True


class FakeClient:
    def __init__(self, payload=b"readonly smoke"):
        self.response = Response(payload)
        self.calls = []

    def get_object(self, bucket, key):
        self.calls.append(("GET", bucket, key))
        return self.response


def test_https_endpoint_accepts_bare_hostname():
    assert mod.normalized_https_endpoint("storage.example.org") == "storage.example.org"


def test_https_endpoint_accepts_https_url():
    assert mod.normalized_https_endpoint("https://storage.example.org/") == "storage.example.org"


@pytest.mark.parametrize("endpoint", [
    "http://storage.example.org",
    "https://user:password@storage.example.org",
    "https://storage.example.org/bucket",
    "https://storage.example.org?secret=123",
    "",
])
def test_unsafe_endpoint_rejected(endpoint):
    with pytest.raises(ValueError):
        mod.normalized_https_endpoint(endpoint)


def test_get_only_with_sha256(monkeypatch):
    payload = b"readonly smoke"
    monkeypatch.setattr(mod, "EXPECTED_SHA256", hashlib.sha256(payload).hexdigest())
    client = FakeClient(payload)
    report = mod.check_object(client)
    assert report["status"] == "passed"
    assert report["formal_v0_ready"] is False
    assert report["read_bytes"] == len(payload)
    assert client.calls == [("GET", "dateloop-data", "_smoke/readonly-check.txt")]
    assert client.response.closed and client.response.released


def test_mismatched_hash_fail_closed():
    report = mod.check_object(FakeClient(b"not the actual object"))
    assert report["status"] == "failed"
    assert report["error_type"] == "ValueError"


def test_access_denied_does_not_leak_error_message():
    class Denied:
        def get_object(self, bucket, key):
            raise PermissionError("sensitive-endpoint-or-access-secret")
    report = mod.check_object(Denied())
    assert report["status"] == "failed"
    assert report["error_type"] == "PermissionError"
    assert "sensitive" not in json.dumps(report)


def test_main_requires_tls(monkeypatch):
    monkeypatch.delenv("MINIO_SECURE", raising=False)
    with pytest.raises(SystemExit):
        mod.main([])


def test_main_validates_https_and_never_reports_credentials(monkeypatch, capsys, tmp_path):
    payload = b"synthetic test object"
    monkeypatch.setattr(mod, "EXPECTED_SHA256", hashlib.sha256(payload).hexdigest())
    monkeypatch.setenv("MINIO_SECURE", "true")
    monkeypatch.setenv("MINIO_ENDPOINT", "https://storage.example.org")
    monkeypatch.setenv("MINIO_ACCESS_KEY", "synthetic-access")
    monkeypatch.setenv("MINIO_SECRET_KEY", "synthetic-secret")
    invocations = []

    def construct(endpoint, access_key, secret_key, secure):
        invocations.append((endpoint, access_key, secret_key, secure))
        return FakeClient(payload)

    monkeypatch.setitem(sys.modules, "minio", SimpleNamespace(Minio=construct))
    path = tmp_path / "private_report.json"
    assert mod.main(["--json-out", str(path)]) == 0
    assert invocations == [("storage.example.org", "synthetic-access", "synthetic-secret", True)]
    displayed = capsys.readouterr().out
    assert "synthetic-access" not in displayed
    assert "synthetic-secret" not in displayed
    saved = path.read_text()
    assert "synthetic-secret" not in saved
    assert json.loads(saved)["status"] == "passed"
    assert not json.loads(saved)["formal_v0_ready"]
    with pytest.raises(FileExistsError):
        mod.main(["--json-out", str(path)])
