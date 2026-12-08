"""Fail-closed behaviour of the inference adapter boundary."""

import hashlib
import json

import pytest
from PIL import Image

from services.inference.adapters import (
    AdapterNotConfigured,
    AdapterUnavailable,
    MockAdapter,
    NativeAdapter,
    create_adapter,
)
from services.inference.adapters.native import map_raw_output, parse_dates

ZERO_HASH = "sha256:" + "0" * 64


def model_payload():
    return {
        "model_id": "mdl_test",
        "pipeline_version": "b-pipeline-v1",
        "components": [
            {
                "role": "detector",
                "weights_uri": "s3://dateloop/models/test/detector.pt",
                "weights_sha256": ZERO_HASH,
                "runtime": "ultralytics",
                "framework": "ultralytics",
                "artifact_format": "pt",
                "input_shape": [3, 640, 640],
                "preprocess": {"version": "b-det-pp-v1"},
                "postprocess": {"version": "b-det-post-v1"},
            },
            {
                "role": "recognizer",
                "weights_uri": "s3://dateloop/models/test/ocr_rec.pdparams",
                "weights_sha256": ZERO_HASH,
                "runtime": "paddleocr",
                "framework": "paddleocr",
                "artifact_format": "pdparams",
                "input_shape": [3, 48, 320],
                "preprocess": {"version": "b-rec-pp-v1"},
                "postprocess": {"version": "b-rec-post-v1"},
            },
        ],
    }


def manifest_payload():
    return {
        "model_id": "mdl_test",
        "pipeline_version": "b-pipeline-v1",
        "components": [
            {
                "role": "detector",
                "weights_sha256": ZERO_HASH,
                "preprocess_version": "b-det-pp-v1",
                "postprocess_version": "b-det-post-v1",
            },
            {
                "role": "recognizer",
                "weights_sha256": ZERO_HASH,
                "preprocess_version": "b-rec-pp-v1",
                "postprocess_version": "b-rec-post-v1",
            },
        ],
    }


def artifact_files(tmp_path):
    detector = tmp_path / "detector.pt"
    recognizer = tmp_path / "ocr_rec.pdparams"
    detector.write_bytes(b"detector")
    recognizer.write_bytes(b"recognizer")
    return {"detector": detector, "recognizer": recognizer}


def test_mock_adapter_marks_output_as_simulated():
    adapter = create_adapter("mock")
    assert isinstance(adapter, MockAdapter)
    assert adapter.is_ready

    result = adapter.predict(Image.new("RGB", (320, 160)))

    assert result.simulated is True
    assert result.parse_status == "success"
    assert set(result.to_parsed_output()) == {
        "detections",
        "ocr",
        "normalized_date",
        "date_format",
        "parse_status",
        "warnings",
    }


def test_unknown_backend_raises():
    with pytest.raises(AdapterNotConfigured, match="unknown inference backend"):
        create_adapter("onnx")


def test_native_requires_both_component_roles(tmp_path):
    payload = model_payload()
    payload["components"] = [payload["components"][0]]

    with pytest.raises(AdapterNotConfigured, match="recognizer"):
        NativeAdapter(payload, artifact_files(tmp_path))


def test_native_requires_local_artifact_paths(tmp_path):
    with pytest.raises(AdapterNotConfigured, match="local artifact paths"):
        NativeAdapter(model_payload(), {})


def test_native_rejects_missing_artifact_file(tmp_path):
    files = artifact_files(tmp_path)
    files["recognizer"] = tmp_path / "missing.pdparams"

    with pytest.raises(AdapterNotConfigured, match="artifact file not found"):
        NativeAdapter(model_payload(), files)


def test_native_rejects_wrong_runtime(tmp_path):
    payload = model_payload()
    payload["components"][0]["runtime"] = "onnxruntime"

    with pytest.raises(AdapterNotConfigured, match="runtime"):
        NativeAdapter(payload, artifact_files(tmp_path))


def test_native_load_fails_closed(tmp_path):
    adapter = NativeAdapter(model_payload(), artifact_files(tmp_path))
    assert adapter.is_ready is False

    with pytest.raises(AdapterUnavailable):
        adapter.load()

    assert adapter.is_ready is False


def test_native_predict_refuses_to_fabricate(tmp_path):
    adapter = NativeAdapter(model_payload(), artifact_files(tmp_path))

    with pytest.raises(AdapterUnavailable, match="refusing to fabricate output"):
        adapter.predict(Image.new("RGB", (320, 160)))


def write_manifest(tmp_path, payload=None, name="artifact_manifest.json"):
    path = tmp_path / name
    path.write_text(json.dumps(payload or manifest_payload()), encoding="utf-8")
    return path


def test_native_accepts_matching_artifact_manifest(tmp_path):
    manifest = write_manifest(tmp_path)
    adapter = NativeAdapter(
        model_payload(),
        artifact_files(tmp_path),
        artifact_manifest_path=manifest,
    )

    assert adapter.artifact_manifest["pipeline_version"] == "b-pipeline-v1"
    with pytest.raises(AdapterUnavailable):
        adapter.load()


def test_native_rejects_manifest_hash_mismatch(tmp_path):
    manifest = write_manifest(tmp_path)

    with pytest.raises(AdapterNotConfigured, match="SHA-256 mismatch"):
        NativeAdapter(
            model_payload(),
            artifact_files(tmp_path),
            artifact_manifest_path=manifest,
            artifact_manifest_sha256="sha256:" + "0" * 64,
        )


def test_native_rejects_manifest_pipeline_mismatch(tmp_path):
    payload = manifest_payload()
    payload["pipeline_version"] = "other-pipeline"
    manifest = write_manifest(tmp_path, payload)

    with pytest.raises(AdapterNotConfigured, match="pipeline_version mismatch"):
        NativeAdapter(
            model_payload(), artifact_files(tmp_path), artifact_manifest_path=manifest
        )


def test_native_rejects_manifest_component_mismatch(tmp_path):
    payload = manifest_payload()
    payload["components"][0]["preprocess_version"] = "wrong-version"
    manifest = write_manifest(tmp_path, payload)

    with pytest.raises(AdapterNotConfigured, match="preprocess version mismatch"):
        NativeAdapter(
            model_payload(), artifact_files(tmp_path), artifact_manifest_path=manifest
        )


def test_native_rejects_missing_pipeline_path(tmp_path):
    with pytest.raises(AdapterNotConfigured, match="pipeline path not found"):
        NativeAdapter(
            model_payload(),
            artifact_files(tmp_path),
            pipeline_path=tmp_path / "missing-pipeline",
        )


def test_native_rejects_invalid_device(tmp_path):
    with pytest.raises(AdapterNotConfigured, match="device must be"):
        NativeAdapter(model_payload(), artifact_files(tmp_path), device="tpu")


def test_native_cuda_load_fails_closed(tmp_path):
    adapter = NativeAdapter(model_payload(), artifact_files(tmp_path), device="cuda")

    with pytest.raises(AdapterUnavailable):
        adapter.load()


def raw_output(text):
    return {
        "detections": [
            {
                "box_index": 0,
                "class_id": 0,
                "label": "date_region",
                "xyxy": [10.0, 20.0, 110.0, 60.0],
                "confidence": 0.9,
                "crop_xyxy": [10, 20, 110, 60],
            }
        ],
        "ocr": [{"box_index": 0, "raw_text": text, "confidence": 0.88}],
        "pipeline_version": "b-raw-date-pipeline-v0.1",
        "preprocess_version": "b-original-xyxy-floorceil-pad-v0.1",
        "postprocess_version": "b-raw-ocr-no-normalize-v0.1",
    }


def test_parse_dates_normalizes_primary_date():
    ocr = [{"text": "生产日期 2026.11.04", "box_index": 0}]

    normalized, fmt, status, warnings = parse_dates(ocr)

    assert normalized == "2026-11-04"
    assert fmt == "YYYY-MM-DD"
    assert status == "success"
    assert warnings == []


def test_parse_dates_flags_multiple_dates():
    ocr = [
        {"text": "生产 2026.11.04", "box_index": 0},
        {"text": "到期 2027-11-04", "box_index": 1},
    ]

    normalized, _, status, warnings = parse_dates(ocr)

    assert normalized == "2026-11-04"
    assert status == "success"
    assert "multiple_dates" in warnings


def test_parse_dates_marks_unparsed_ocr_partial():
    normalized, fmt, status, warnings = parse_dates([{"text": "LOT 12345"}])

    assert normalized is None
    assert fmt is None
    assert status == "partial"
    assert "no_date_parsed" in warnings


def test_parse_dates_accepts_day_first_four_digit_year():
    normalized, _, status, warnings = parse_dates([{"text": "Best before 13/12/2014"}])

    assert normalized == "2014-12-13"
    assert status == "success"
    assert warnings == []


def test_parse_dates_warns_on_ambiguous_day_month():
    normalized, _, _, warnings = parse_dates([{"text": "B.04.09.2022"}])

    assert normalized == "2022-09-04"
    assert "ambiguous_day_month" in warnings


def test_parse_dates_accepts_day_first_two_digit_year():
    normalized, _, _, warnings = parse_dates([{"text": "17/08/22 22194"}])

    assert normalized == "2022-08-17"
    assert "ambiguous_two_digit_year" in warnings
    assert "ambiguous_date_order" in warnings


def test_parse_dates_accepts_year_first_two_digit_year():
    normalized, _, _, warnings = parse_dates([{"text": "21.08.21"}])

    assert normalized == "2021-08-21"
    assert "ambiguous_two_digit_year" in warnings
    assert "ambiguous_date_order" not in warnings


def test_parse_dates_flags_ambiguous_two_digit_order():
    normalized, _, _, warnings = parse_dates([{"text": "31.01.10"}])

    assert normalized == "2010-01-31"
    assert "ambiguous_date_order" in warnings


def test_parse_dates_accepts_chinese_date_markers():
    normalized, _, _, warnings = parse_dates([{"text": "生产日期 2026年11月4日"}])

    assert normalized == "2026-11-04"
    assert warnings == []


def test_parse_dates_ignores_version_like_numbers():
    normalized, _, status, warnings = parse_dates([{"text": "LOT 1.2.3"}])

    assert normalized is None
    assert status == "partial"
    assert "no_date_parsed" in warnings


def test_parse_dates_rejects_invalid_calendar_date():
    normalized, _, status, _ = parse_dates([{"text": "31/02/2020"}])

    assert normalized is None
    assert status == "partial"


def test_parse_dates_counts_multiple_formats():
    ocr = [
        {"text": "生产 2026.11.04", "box_index": 0},
        {"text": "到期 13/12/2027", "box_index": 1},
    ]

    normalized, _, status, warnings = parse_dates(ocr)

    assert normalized == "2026-11-04"
    assert status == "success"
    assert "multiple_dates" in warnings


def test_map_raw_output_uses_real_pipeline_shape():
    result = map_raw_output(raw_output("2026.11.04"))

    assert result.simulated is False
    assert result.normalized_date == "2026-11-04"
    assert result.detections[0]["box"]["x1"] == 10.0
    assert result.detections[0]["score"] == 0.9
    assert result.ocr[0]["text"] == "2026.11.04"
    assert result.preprocess_version.startswith("b-")
    assert result.to_parsed_output()["parse_status"] == "success"


def test_native_load_requires_paddleocr_source(tmp_path):
    pipeline = tmp_path / "pipeline"
    pipeline.mkdir()
    (pipeline / "real_backends.py").write_text("", encoding="utf-8")
    manifest = write_manifest(tmp_path)
    adapter = NativeAdapter(
        model_payload(),
        artifact_files(tmp_path),
        artifact_manifest_path=manifest,
        pipeline_path=pipeline,
    )

    with pytest.raises(AdapterUnavailable, match="PaddleOCR source"):
        adapter.load()


def sha256_of(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def test_native_verifies_actual_weight_hashes(tmp_path):
    files = artifact_files(tmp_path)
    payload = model_payload()
    payload["components"][0]["weights_sha256"] = sha256_of(b"detector")
    payload["components"][1]["weights_sha256"] = sha256_of(b"recognizer")
    adapter = NativeAdapter(payload, files)

    adapter._verify_artifact_hashes()


def test_native_rejects_weight_sha_mismatch(tmp_path):
    files = artifact_files(tmp_path)
    payload = model_payload()
    payload["components"][0]["weights_sha256"] = sha256_of(b"wrong")
    payload["components"][1]["weights_sha256"] = sha256_of(b"recognizer")
    adapter = NativeAdapter(payload, files)

    with pytest.raises(AdapterNotConfigured, match="weights SHA-256 mismatch"):
        adapter._verify_artifact_hashes()
