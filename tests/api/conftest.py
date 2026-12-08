import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app import api  # noqa: E402
from app.config import Settings  # noqa: E402
from app.main import app  # noqa: E402
from app.storage import MemoryObjectStore  # noqa: E402
from app.store import MemoryStore  # noqa: E402


@pytest.fixture(autouse=True)
def reset_state():
    api.store = MemoryStore()
    api.object_store = MemoryObjectStore()
    api.settings.admission_policy_path = str(
        ROOT / "tests" / "fixtures" / "admission_policy_active.json"
    )
    yield


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def settings():
    return Settings()


@pytest.fixture
def internal_headers(settings):
    return {"Authorization": "Bearer " + settings.internal_api_token}


@pytest.fixture
def admin_headers(settings):
    return {"Authorization": "Bearer " + settings.admin_api_token}
