"""Regression tests for the v0.3 `pad_stage` payload migration (Alembic 0002)."""

import copy

import pytest
from pydantic import ValidationError

from app.payload_compat import downgrade_model_payload, upgrade_model_payload
from app.schemas import Component

ZERO_HASH = "sha256:" + "0" * 64


def legacy_model_payload():
    """A model row as persisted before contract v0.3 (no pad_stage)."""
    return {
        "model_id": "mdl_legacy",
        "components": [
            {
                "artifact_id": "art_00000000000000000000000000",
                "role": "detector",
                "weights_uri": "s3://dateloop/models/mock/detector.pt",
                "weights_sha256": ZERO_HASH,
                "framework": "ultralytics",
                "artifact_format": "pt",
                "runtime": "ultralytics",
                "version": "yolov8n",
                "input_shape": [3, 640, 640],
                "preprocess": {
                    "version": "det-pp-v1",
                    "color_space": "BGR",
                    "color_conversion": "BGR_to_RGB",
                    "resize_mode": "letterbox",
                    "pad_value": 114,
                    "normalize": {"mean": [0.0, 0.0, 0.0], "std": [1.0, 1.0, 1.0], "scale": 0.0039215686},
                },
                "postprocess": {
                    "version": "det-post-v1",
                    "decode": "yolo",
                    "coordinate_mapping": "letterbox_to_original",
                },
            },
            {
                "artifact_id": "art_11111111111111111111111111",
                "role": "recognizer",
                "weights_uri": "s3://dateloop/models/mock/ocr_rec.pdparams",
                "weights_sha256": ZERO_HASH,
                "framework": "paddleocr",
                "artifact_format": "pdparams",
                "runtime": "paddleocr",
                "version": "PP-OCRv5_mobile_rec",
                "input_shape": [3, 48, 320],
                "preprocess": {
                    "version": "rec-pp-v1",
                    "color_space": "BGR",
                    "color_conversion": "none",
                    "resize_mode": "RecResizeImg",
                    "pad_value": 0,
                    "normalize": {"mean": [0.5, 0.5, 0.5], "std": [0.5, 0.5, 0.5], "scale": 0.0039215686},
                },
                "postprocess": {
                    "version": "rec-post-v1",
                    "decode": "ctc",
                    "coordinate_mapping": "none",
                },
            },
        ],
    }


def test_legacy_payload_fails_current_schema():
    with pytest.raises(ValidationError):
        for component in legacy_model_payload()["components"]:
            Component.model_validate(component)


def test_upgrade_adds_pad_stage_by_role():
    upgraded, changed = upgrade_model_payload(legacy_model_payload())

    assert changed is True
    detector, recognizer = upgraded["components"]
    assert detector["preprocess"]["pad_stage"] == "pixel_domain"
    assert recognizer["preprocess"]["pad_stage"] == "normalized_tensor"
    # The upgraded payload must satisfy the current contract schema.
    for component in upgraded["components"]:
        Component.model_validate(component)


def test_upgrade_uses_component_index_without_role():
    payload = {
        "components": [
            {"preprocess": {"version": "v1", "pad_value": 114}},
            {"preprocess": {"version": "v1", "pad_value": 0}},
        ]
    }
    upgraded, changed = upgrade_model_payload(payload)

    assert changed is True
    assert upgraded["components"][0]["preprocess"]["pad_stage"] == "pixel_domain"
    assert upgraded["components"][1]["preprocess"]["pad_stage"] == "normalized_tensor"


def test_upgrade_is_idempotent_and_does_not_mutate_input():
    original = legacy_model_payload()
    snapshot = copy.deepcopy(original)

    upgraded, changed = upgrade_model_payload(original)
    assert changed is True
    assert original == snapshot  # pure function

    again, changed_again = upgrade_model_payload(upgraded)
    assert changed_again is False
    assert again == upgraded


def test_upgrade_skips_other_payload_shapes():
    cases = [
        None,
        {},
        {"components": "not-a-list"},
        {"components": [{"role": "detector"}]},  # no preprocess
        {"components": [{"preprocess": {"version": "v1"}}]},  # no pad_value
        {"components": [{"preprocess": {"version": "v1", "pad_stage": "pixel_domain"}}]},
    ]
    for payload in cases:
        result, changed = upgrade_model_payload(payload)
        assert changed is False
        assert result == payload


def test_legacy_roleless_real_payload_upgrades():
    payload = legacy_model_payload()
    for component in payload["components"]:
        component.pop("role")

    upgraded, changed = upgrade_model_payload(payload)

    assert changed is True
    stages = [c["preprocess"]["pad_stage"] for c in upgraded["components"]]
    assert stages == ["pixel_domain", "normalized_tensor"]


def test_downgrade_removes_pad_stage():
    upgraded, _ = upgrade_model_payload(legacy_model_payload())

    downgraded, changed = downgrade_model_payload(upgraded)

    assert changed is True
    assert "pad_stage" not in downgraded["components"][0]["preprocess"]
    assert "pad_stage" not in downgraded["components"][1]["preprocess"]
    assert downgraded == legacy_model_payload()


def test_downgrade_is_idempotent():
    legacy = legacy_model_payload()

    downgraded, changed = downgrade_model_payload(legacy)

    assert changed is False
    assert downgraded == legacy
