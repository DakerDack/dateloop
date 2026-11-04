import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "contracts" / "schemas"
EXAMPLE_DIR = ROOT / "contracts" / "examples"
OPENAPI_PATH = ROOT / "contracts" / "openapi.json"


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def schemas():
    result = {}
    for path in sorted(SCHEMA_DIR.glob("*.schema.json")):
        name = path.name.replace(".schema.json", "")
        result[name] = _load(path)
    return result


@pytest.fixture(scope="session")
def registry(schemas):
    reg = Registry()
    for schema in schemas.values():
        reg = reg.with_resource(schema["$id"], Resource.from_contents(schema))
    return reg


@pytest.fixture(scope="session")
def validators(schemas, registry):
    return {
        name: Draft202012Validator(
            schema, registry=registry, format_checker=FormatChecker()
        )
        for name, schema in schemas.items()
    }


@pytest.fixture(scope="session")
def examples():
    result = {}
    for path in sorted(EXAMPLE_DIR.glob("*.json")):
        result[path.stem] = _load(path)
    return result


@pytest.fixture(scope="session")
def openapi():
    return _load(OPENAPI_PATH)
