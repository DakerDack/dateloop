from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

REQUIRED_PATHS = {
    "/health",
    "/health/ready",
    "/api/v1/predict",
    "/api/v1/predictions/{snapshot_id}",
    "/api/v1/feedback",
    "/api/v1/feedback/{feedback_id}",
    "/api/v1/feedback/stats",
    "/api/v1/datasets/publish",
    "/api/v1/datasets",
    "/api/v1/datasets/{dataset_id}",
    "/api/v1/models",
    "/api/v1/models/{model_id}",
    "/api/v1/deployments/switch",
    "/api/v1/deployments/rollback",
    "/api/v1/deployments",
    "/api/v1/deployments/audit",
    "/api/v1/media/{token}",
}


def _walk_refs(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                yield value
            else:
                for item in _walk_refs(value):
                    yield item
    elif isinstance(node, list):
        for item in node:
            for ref in _walk_refs(item):
                yield ref


def test_openapi_version_and_required_paths(openapi):
    assert openapi["openapi"].startswith("3.1")
    assert openapi["info"]["title"]
    assert REQUIRED_PATHS.issubset(set(openapi["paths"]))


def test_operation_ids_are_unique(openapi):
    operation_ids = []
    for path_item in openapi["paths"].values():
        for method, operation in path_item.items():
            if method.lower() in {"get", "post", "put", "patch", "delete"}:
                operation_ids.append(operation["operationId"])
    assert len(operation_ids) == len(set(operation_ids))


def test_external_refs_point_to_existing_files(openapi):
    refs = [ref for ref in _walk_refs(openapi) if ref.startswith("./")]
    assert refs, "expected external schema refs"
    for ref in refs:
        target = (ROOT / "contracts" / ref).resolve()
        assert target.is_file(), "missing ref target: " + str(target)


def test_feedback_requires_idempotency_key(openapi):
    operation = openapi["paths"]["/api/v1/feedback"]["post"]
    headers = [p for p in operation.get("parameters", []) if p.get("in") == "header"]
    assert any(p.get("name") == "Idempotency-Key" and p.get("required") for p in headers)


def test_admin_operations_use_admin_bearer(openapi):
    for path in ("/api/v1/deployments/switch", "/api/v1/deployments/rollback"):
        operation = openapi["paths"][path]["post"]
        assert operation["security"] == [{"adminBearer": []}]


def test_internal_operations_use_internal_bearer(openapi):
    for path in ("/api/v1/predict", "/api/v1/feedback", "/api/v1/models"):
        operation = openapi["paths"][path]["post"]
        assert operation["security"] == [{"internalBearer": []}]


def test_security_schemes_exist(openapi):
    schemes = openapi["components"]["securitySchemes"]
    assert schemes["internalBearer"]["scheme"] == "bearer"
    assert schemes["adminBearer"]["scheme"] == "bearer"
