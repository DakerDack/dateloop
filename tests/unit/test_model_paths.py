"""Per-model native artifact layout and cache revalidation."""

import hashlib
import json

import pytest

from services.inference.adapters import AdapterNotConfigured, NativeAdapter
from services.inference.adapters.model_paths import (
    MANIFEST_NAME,
    MANIFEST_SHA_NAME,
    resolve_model_layout,
)

MODEL_ID = "mdl_" + "A" * 26
OTHER_ID = "mdl_" + "B" * 26


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def write_manifest(model_dir, components, model_id=MODEL_ID):
    document = {
        "model_id": model_id,
        "pipeline_version": "b-pipeline-v1",
        "components": [
            {
                "role": role,
                "weights_path": relative,
                "weights_sha256": digest,
                "preprocess_version": "pp-" + role,
                "postprocess_version": "post-" + role,
            }
            for role, relative, digest in components
        ],
    }
    raw = json.dumps(document).encode("utf-8")
    (model_dir / MANIFEST_NAME).write_bytes(raw)
    (model_dir / MANIFEST_SHA_NAME).write_text(sha(raw) + "\n", encoding="ascii")
    return document


def build_model(tmp_path, model_id=MODEL_ID, detector_bytes=b"detector-weights",
                recognizer_bytes=b"recognizer-weights"):
    model_dir = tmp_path / model_id
    (model_dir / "detector").mkdir(parents=True)
    (model_dir / "recognizer").mkdir()
    (model_dir / "pipeline").mkdir()
    (model_dir / "detector" / "best.pt").write_bytes(detector_bytes)
    (model_dir / "recognizer" / "best_accuracy.pdparams").write_bytes(recognizer_bytes)
    (model_dir / "pipeline" / "real_backends.py").write_text("# fake\n", encoding="utf-8")
    components = [
        ("detector", "detector/best.pt", sha(detector_bytes)),
        ("recognizer", "recognizer/best_accuracy.pdparams", sha(recognizer_bytes)),
    ]
    write_manifest(model_dir, components, model_id=model_id)
    model = {
        "model_id": model_id,
        "pipeline_version": "b-pipeline-v1",
        "config_uri": "s3://bucket/models/%s/config.json" % model_id,
        "config_hash": sha(b"config"),
        "components": [
            {
                "role": role,
                "weights_uri": "s3://bucket/models/%s/%s" % (model_id, relative),
                "weights_sha256": digest,
                "runtime": "ultralytics" if role == "detector" else "paddleocr",
                "framework": "ultralytics" if role == "detector" else "paddleocr",
                "artifact_format": "pt" if role == "detector" else "pdparams",
                "input_shape": [3, 640, 640],
                "preprocess": {"version": "pp-" + role},
                "postprocess": {"version": "post-" + role},
            }
            for role, relative, digest in components
        ],
    }
    (model_dir / "config.json").write_bytes(b"config")
    return model, model_dir


def test_resolves_each_model_from_its_own_uri(tmp_path):
    model, model_dir = build_model(tmp_path)
    layout = resolve_model_layout(model, tmp_path)

    assert layout.model_id == MODEL_ID
    assert layout.model_dir == model_dir
    assert layout.artifact_paths["detector"] == model_dir / "detector" / "best.pt"
    assert layout.artifact_paths["recognizer"] == model_dir / "recognizer" / "best_accuracy.pdparams"
    assert layout.manifest_path == model_dir / MANIFEST_NAME
    assert layout.pipeline_path == model_dir / "pipeline"
    assert layout.config_path == model_dir / "config.json"


def test_resolves_two_models_independently(tmp_path):
    first, _ = build_model(tmp_path, MODEL_ID, b"v0-weights", b"v0-ocr")
    second, _ = build_model(tmp_path, OTHER_ID, b"v1-weights", b"v1-ocr")

    first_layout = resolve_model_layout(first, tmp_path)
    second_layout = resolve_model_layout(second, tmp_path)

    assert first_layout.model_id != second_layout.model_id
    assert first_layout.artifact_paths["detector"] != second_layout.artifact_paths["detector"]
    assert first_layout.manifest_sha256 != second_layout.manifest_sha256
    assert first_layout.artifact_paths["detector"].read_bytes() == b"v0-weights"
    assert second_layout.artifact_paths["detector"].read_bytes() == b"v1-weights"


def test_rejects_missing_manifest(tmp_path):
    model, model_dir = build_model(tmp_path)
    (model_dir / MANIFEST_NAME).unlink()

    with pytest.raises(AdapterNotConfigured, match="regular artifact file"):
        resolve_model_layout(model, tmp_path)


def test_rejects_weights_uri_for_another_model(tmp_path):
    model, _ = build_model(tmp_path)
    model["components"][0]["weights_uri"] = "s3://bucket/models/%s/detector/best.pt" % OTHER_ID

    with pytest.raises(AdapterNotConfigured, match="not under models"):
        resolve_model_layout(model, tmp_path)


def test_rejects_path_traversal(tmp_path):
    model, _ = build_model(tmp_path)
    model["components"][0]["weights_uri"] = "s3://bucket/models/%s/../detector/best.pt" % MODEL_ID

    with pytest.raises(AdapterNotConfigured, match="unsafe model artifact path"):
        resolve_model_layout(model, tmp_path)


def test_rejects_missing_models_root(tmp_path):
    model, _ = build_model(tmp_path)
    with pytest.raises(AdapterNotConfigured, match="NATIVE_MODELS_ROOT"):
        resolve_model_layout(model, "")


def test_rejects_manifest_sha_mismatch(tmp_path):
    model, model_dir = build_model(tmp_path)
    (model_dir / MANIFEST_SHA_NAME).write_text("sha256:" + "0" * 64 + "\n", encoding="ascii")

    with pytest.raises(AdapterNotConfigured, match="manifest SHA-256 mismatch"):
        resolve_model_layout(model, tmp_path)


def test_rejects_manifest_component_path_mismatch(tmp_path):
    model, model_dir = build_model(tmp_path)
    document = json.loads((model_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    document["components"][0]["weights_path"] = "detector/other.pt"
    raw = json.dumps(document).encode("utf-8")
    (model_dir / MANIFEST_NAME).write_bytes(raw)
    (model_dir / MANIFEST_SHA_NAME).write_text(sha(raw) + "\n", encoding="ascii")

    with pytest.raises(AdapterNotConfigured, match="weights_path mismatch"):
        resolve_model_layout(model, tmp_path)


def test_rejects_config_hash_mismatch(tmp_path):
    model, model_dir = build_model(tmp_path)
    (model_dir / "config.json").write_bytes(b"different-config")

    with pytest.raises(AdapterNotConfigured, match="config SHA-256 mismatch"):
        resolve_model_layout(model, tmp_path)


def test_cached_adapter_detects_weight_replacement(tmp_path):
    model, model_dir = build_model(tmp_path)
    layout = resolve_model_layout(model, tmp_path)
    adapter = NativeAdapter(
        model,
        layout.artifact_paths,
        artifact_manifest_path=layout.manifest_path,
        artifact_manifest_sha256=layout.manifest_sha256,
        pipeline_path=layout.pipeline_path,
    )
    adapter.record_file_stats()
    adapter.verify_cached()

    (model_dir / "detector" / "best.pt").write_bytes(b"tampered-weights")
    with pytest.raises(AdapterNotConfigured, match="cached weights SHA-256 mismatch"):
        adapter.verify_cached()


def test_cached_adapter_full_rehash_interval(tmp_path):
    model, model_dir = build_model(tmp_path)
    layout = resolve_model_layout(model, tmp_path)
    adapter = NativeAdapter(
        model,
        layout.artifact_paths,
        artifact_manifest_path=layout.manifest_path,
        artifact_manifest_sha256=layout.manifest_sha256,
        pipeline_path=layout.pipeline_path,
        cache_revalidate_seconds=0,
    )
    adapter.record_file_stats()
    target = model_dir / "detector" / "best.pt"
    original = target.read_bytes()
    target.write_bytes(b"X" * len(original))

    with pytest.raises(AdapterNotConfigured, match="cached weights SHA-256 mismatch"):
        adapter.verify_cached()


def test_cached_adapter_detects_manifest_replacement(tmp_path):
    model, model_dir = build_model(tmp_path)
    layout = resolve_model_layout(model, tmp_path)
    adapter = NativeAdapter(
        model,
        layout.artifact_paths,
        artifact_manifest_path=layout.manifest_path,
        artifact_manifest_sha256=layout.manifest_sha256,
        pipeline_path=layout.pipeline_path,
    )
    adapter.record_file_stats()
    (model_dir / MANIFEST_NAME).write_bytes(b"{}")

    with pytest.raises(AdapterNotConfigured, match="cached artifact manifest changed"):
        adapter.verify_cached()
