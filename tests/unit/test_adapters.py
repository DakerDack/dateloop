"""Fail-closed behaviour of the inference adapter boundary."""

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
