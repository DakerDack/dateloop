"""Compatibility transforms for persisted contract payloads.

Contract v0.3 made `pad_stage` mandatory whenever `pad_value` is present.
Models registered before that change have a `pad_value` but no `pad_stage`,
so reading them with the current Pydantic schema fails. Alembic revision
0002 uses these helpers as a data migration.

The helpers are pure functions so they can be unit-tested without a database.
"""

import copy
from typing import Tuple


def _stage_for(component, index):
    role = component.get("role")
    if role == "recognizer":
        return "normalized_tensor"
    if role == "detector":
        return "pixel_domain"
    # Legacy payloads without role still follow the V0 component order.
    return "normalized_tensor" if index == 1 else "pixel_domain"


def _map_preprocess(payload, mutate):
    if not isinstance(payload, dict):
        return payload, False
    components = payload.get("components")
    if not isinstance(components, list):
        return payload, False

    result = copy.deepcopy(payload)
    changed = False
    for index, component in enumerate(result["components"]):
        if not isinstance(component, dict):
            continue
        preprocess = component.get("preprocess")
        if not isinstance(preprocess, dict):
            continue
        if mutate(preprocess, component, index):
            changed = True
    return result, changed


def upgrade_model_payload(payload: dict) -> Tuple[dict, bool]:
    """Add the missing `pad_stage` to legacy model components."""

    def mutate(preprocess, component, index):
        if "pad_value" not in preprocess or "pad_stage" in preprocess:
            return False
        preprocess["pad_stage"] = _stage_for(component, index)
        return True

    return _map_preprocess(payload, mutate)


def downgrade_model_payload(payload: dict) -> Tuple[dict, bool]:
    """Remove `pad_stage` so the payload matches the pre-v0.3 schema."""

    def mutate(preprocess, component, index):
        if "pad_stage" not in preprocess:
            return False
        preprocess.pop("pad_stage", None)
        return True

    return _map_preprocess(payload, mutate)
