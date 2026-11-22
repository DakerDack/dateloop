"""Core-field annotation hash validation (contract v0.3)."""

import hashlib
import json

import pytest

from scripts.validate_manifest import annotation_core_hash, check_annotation_hashes


def annotation_payload(**overrides):
    payload = {
        "annotation_id": "ann_00000000000000000000000000",
        "sample_id": "smp_00000000000000000000000000",
        "boxes": [
            {"x1": 10.0, "y1": 20.0, "x2": 110.0, "y2": 60.0, "label": "date_region"}
        ],
        "ocr": [
            {
                "box_index": 0,
                "raw_text": "2026.11.04",
                "normalize_rule_version": "date-norm-v1",
            }
        ],
        "label_config_version": "ls-date-v1",
    }
    payload.update(overrides)
    return payload


def test_hash_matches_contract_canonical_rule():
    annotation = annotation_payload()
    canonical = {
        key: annotation[key]
        for key in ("sample_id", "boxes", "ocr", "label_config_version")
    }
    expected = "sha256:" + hashlib.sha256(
        json.dumps(
            canonical,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()

    assert annotation_core_hash(annotation) == expected


def test_hash_ignores_non_core_fields():
    base = annotation_payload(annotation_sha256="sha256:" + "a" * 64)
    extended = annotation_payload(
        annotation_sha256="sha256:" + "b" * 64,
        created_at="2026-11-18T00:00:00Z",
        annotator_id="anon_test",
    )

    assert annotation_core_hash(base) == annotation_core_hash(extended)


def test_hash_requires_all_core_fields():
    annotation = annotation_payload()
    annotation.pop("ocr")

    with pytest.raises(ValueError, match="ocr"):
        annotation_core_hash(annotation)


def write_annotation(directory, annotation):
    path = directory / (annotation["annotation_id"] + ".json")
    path.write_text(json.dumps(annotation, ensure_ascii=False), encoding="utf-8")
    return path


def manifest_with(annotation):
    return {
        "rows": [
            {
                "sample_id": annotation["sample_id"],
                "annotation_id": annotation["annotation_id"],
                "annotation_sha256": annotation_core_hash(annotation),
            }
        ]
    }


def test_check_accepts_matching_file(tmp_path):
    annotation = annotation_payload()
    write_annotation(tmp_path, annotation)

    assert check_annotation_hashes(manifest_with(annotation), tmp_path) == []


def test_check_detects_tampered_boxes(tmp_path):
    annotation = annotation_payload()
    document = manifest_with(annotation)
    annotation["boxes"][0]["x2"] = 120.0
    write_annotation(tmp_path, annotation)

    errors = check_annotation_hashes(document, tmp_path)

    assert any("annotation_sha256 mismatch" in error for error in errors)


def test_check_detects_missing_file(tmp_path):
    annotation = annotation_payload()
    document = manifest_with(annotation)

    errors = check_annotation_hashes(document, tmp_path)

    assert any("annotation file not found" in error for error in errors)


def test_check_detects_declared_hash_mismatch(tmp_path):
    annotation = annotation_payload(annotation_sha256="sha256:" + "c" * 64)
    write_annotation(tmp_path, annotation)

    errors = check_annotation_hashes(manifest_with(annotation), tmp_path)

    assert any("declares a different annotation_sha256" in error for error in errors)


def test_check_detects_sample_id_mismatch(tmp_path):
    annotation = annotation_payload()
    document = manifest_with(annotation)
    document["rows"][0]["sample_id"] = "smp_11111111111111111111111111"
    write_annotation(tmp_path, annotation)

    errors = check_annotation_hashes(document, tmp_path)

    assert any("sample_id mismatch" in error for error in errors)
