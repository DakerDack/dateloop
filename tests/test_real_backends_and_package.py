"""All tests in this file are SYNTHETIC; no actual trained models or metrics."""
import hashlib
import json
import sys
import types
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.model_evolution import package_native, real_backends
from scripts.model_evolution.reference_pipeline import RawDatePipeline, ReferencePipelineError

ID = "mdl_" + "A" * 26
DATA = "ds_" + "B" * 26
MANIFEST_SHA = "c" * 64


def make_package_fixture(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    names = {
        "detector_weights": "best.pt",
        "recognizer_weights": "best_accuracy.pdparams",
        "recognizer_config": "config.yml",
        "dictionary": "dictionary.txt",
        "environment_lock": "environment.lock",
    }
    paths = {}
    for name, file in names.items():
        paths[name] = source / file
        paths[name].write_bytes(("SYNTHETIC TEST ONLY: " + name).encode())
    pipeline_dir = Path(package_native.__file__).resolve().parent
    paths["reference_pipeline"] = pipeline_dir / "reference_pipeline.py"
    paths["real_backends"] = pipeline_dir / "real_backends.py"
    yolo = {
        "status": "completed", "mode": "train", "split": "val",
        "dataset_version": DATA, "dataset_manifest_sha256": MANIFEST_SHA,
        "weights_sha256": package_native.file_sha(paths["detector_weights"]),
        "metrics": {"map50": 0.5, "map50_95": 0.3},
    }
    ocr = {
        "status": "completed", "dataset_version": DATA,
        "manifest_sha256": MANIFEST_SHA,
        "paddleocr_source_commit": package_native.PINNED_OCR_COMMIT,
        "best_weights_sha256": package_native.file_sha(paths["recognizer_weights"]),
        "resolved_config_sha256": package_native.file_sha(paths["recognizer_config"]),
    }
    paths["yolo_metadata"] = source / "yolo.json"
    paths["ocr_metadata"] = source / "ocr.json"
    paths["yolo_metadata"].write_text(json.dumps(yolo))
    paths["ocr_metadata"].write_text(json.dumps(ocr))
    return {"root": tmp_path / "package", "model_id": ID,
            "dataset_id": DATA, **paths}


def test_real_backend_device_rejects_invalid():
    for value in ("gpu:0", "auto", "cuda:-1", "cuda:x", ""):
        with pytest.raises(ValueError):
            real_backends._device(value)
    assert real_backends._device("cpu") == "cpu"
    assert real_backends._device("cuda:0") == "cuda:0"


def test_real_backend_rejects_missing_model(tmp_path):
    with pytest.raises(FileNotFoundError):
        real_backends.UltralyticsDateDetector(tmp_path / "no.pt")


class FakeTensor:
    def __init__(self, data):
        self.data = data

    def detach(self):
        return self

    def cpu(self):
        return self

    def tolist(self):
        return self.data


class FakeBoxes:
    xyxy = FakeTensor([[2.1, 3.1, 12.2, 8.2]])
    conf = FakeTensor([0.81])
    cls = FakeTensor([0.0])


class FakeYOLO:
    def __init__(self, _: str):
        self.names = {0: "date_region"}

    def predict(self, **kwargs):
        assert kwargs["device"] == "cpu"
        assert kwargs["source"].size == (20, 10)
        return [types.SimpleNamespace(orig_shape=(10, 20), boxes=FakeBoxes())]


def test_real_yolo_backend_to_reference_pipeline(tmp_path, monkeypatch):
    weights = tmp_path / "real-looking-but-synthetic.pt"
    weights.write_bytes(b"SYNTHETIC")
    monkeypatch.setitem(sys.modules, "ultralytics", types.SimpleNamespace(YOLO=FakeYOLO))
    detector = real_backends.UltralyticsDateDetector(weights)
    recog = types.SimpleNamespace(recognize=lambda crop: ("raw.2026", 0.9))
    result = RawDatePipeline(detector, recog).predict_raw(Image.new("RGB", (20, 10)))
    assert result["detections"][0]["xyxy"] == [2.1, 3.1, 12.2, 8.2]
    assert result["ocr"][0]["raw_text"] == "raw.2026"
    assert result["ocr"][0]["box_index"] == 0
    assert "normalized_date" not in result


def test_real_yolo_backend_rejects_generic_coco(tmp_path, monkeypatch):
    weights = tmp_path / "generic.pt"
    weights.write_bytes(b"SYNTHETIC")
    class Generic(FakeYOLO):
        def __init__(self, name):
            self.names = {0: "person"}
    monkeypatch.setitem(sys.modules, "ultralytics", types.SimpleNamespace(YOLO=Generic))
    with pytest.raises(ValueError, match="date_region"):
        real_backends.UltralyticsDateDetector(weights)


def test_real_yolo_rejects_wrong_result_frame(tmp_path, monkeypatch):
    weights = tmp_path / "x.pt"
    weights.write_bytes(b"SYNTHETIC")
    class Wrong(FakeYOLO):
        def predict(self, **kwargs):
            return [types.SimpleNamespace(orig_shape=(100, 200), boxes=FakeBoxes())]
    monkeypatch.setitem(sys.modules, "ultralytics", types.SimpleNamespace(YOLO=Wrong))
    detector = real_backends.UltralyticsDateDetector(weights)
    with pytest.raises(ReferencePipelineError, match="original image"):
        detector.detect(Image.new("RGB", (20, 10)))


def test_package_requires_completed_metadata(tmp_path):
    args = make_package_fixture(tmp_path)
    ocr = json.loads(args["ocr_metadata"].read_text())
    ocr["status"] = "running"
    args["ocr_metadata"].write_text(json.dumps(ocr))
    with pytest.raises(ValueError, match="not completed"):
        package_native.build_package(**args)
    assert not args["root"].exists()


def test_package_rejects_bad_dataset_or_model_id(tmp_path):
    args = make_package_fixture(tmp_path)
    with pytest.raises(ValueError, match="model_id"):
        package_native.build_package(**{**args, "model_id": "mdl-not-ulid"})
    with pytest.raises(ValueError, match="dataset_id"):
        package_native.build_package(**{**args, "dataset_id": "legacy-v0"})
    assert not args["root"].exists()


def test_package_rejects_mixed_dataset_versions(tmp_path):
    args = make_package_fixture(tmp_path)
    ocr = json.loads(args["ocr_metadata"].read_text())
    ocr["dataset_version"] = "ds_" + "C" * 26
    args["ocr_metadata"].write_text(json.dumps(ocr))
    with pytest.raises(ValueError, match="dataset version mismatch"):
        package_native.build_package(**args)


def test_package_rejects_fake_yolo_checkpoint(tmp_path):
    args = make_package_fixture(tmp_path)
    args["detector_weights"].write_bytes(b"modified")
    with pytest.raises(ValueError, match="does not match training metadata"):
        package_native.build_package(**args)


def test_package_rejects_missing_validation(tmp_path):
    args = make_package_fixture(tmp_path)
    yolo = json.loads(args["yolo_metadata"].read_text())
    yolo["metrics"] = {}
    args["yolo_metadata"].write_text(json.dumps(yolo))
    with pytest.raises(ValueError, match="validation metrics"):
        package_native.build_package(**args)


def test_build_package_is_C_manifest_compatible(tmp_path):
    args = make_package_fixture(tmp_path)
    manifest = package_native.build_package(**args)
    assert manifest["model_id"] == ID
    assert manifest["dataset_id"] == DATA
    assert [x["role"] for x in manifest["components"]] == ["detector", "recognizer"]
    assert [x["runtime"] for x in manifest["components"]] == ["ultralytics", "paddleocr"]
    for comp in manifest["components"]:
        assert comp["weights_sha256"].startswith("sha256:")
        assert comp["preprocess_version"]
        assert comp["postprocess_version"]
    assert manifest["pipeline_version"]
    assert manifest["deployment_approved"] is False
    assert package_native.verify_package(args["root"]) == manifest
    with pytest.raises(FileExistsError):
        package_native.build_package(**args)


def test_package_detects_modified_weight(tmp_path):
    args = make_package_fixture(tmp_path)
    package_native.build_package(**args)
    path = args["root"] / "detector/best.pt"
    path.write_bytes(path.read_bytes() + b"EVIL")
    with pytest.raises(ValueError, match="modified"):
        package_native.verify_package(args["root"])


def test_package_detects_manifest_path_traversal(tmp_path):
    args = make_package_fixture(tmp_path)
    package_native.build_package(**args)
    path = args["root"] / "artifact_manifest.json"
    manifest = json.loads(path.read_text())
    manifest["files"]["environment_lock"]["path"] = "../secrets.txt"
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="unsafe"):
        package_native.verify_package(args["root"])


def test_package_detects_version_mismatch(tmp_path):
    args = make_package_fixture(tmp_path)
    package_native.build_package(**args)
    path = args["root"] / "artifact_manifest.json"
    manifest = json.loads(path.read_text())
    manifest["components"][0]["preprocess_version"] = "different"
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="component metadata mismatch"):
        package_native.verify_package(args["root"])


def test_package_rejects_modified_pipeline_source(tmp_path):
    args = make_package_fixture(tmp_path)
    fake_code = tmp_path / "fake_code.py"
    fake_code.write_text("print('not the reference pipeline')\n")
    with pytest.raises(ValueError, match="pipeline code differs"):
        package_native.build_package(**{**args, "real_backends": fake_code})


def test_package_rejects_ocr_source_mismatch(tmp_path):
    args = make_package_fixture(tmp_path)
    ocr = json.loads(args["ocr_metadata"].read_text())
    ocr["paddleocr_source_commit"] = "different"
    args["ocr_metadata"].write_text(json.dumps(ocr))
    with pytest.raises(ValueError, match="revision mismatch"):
        package_native.build_package(**args)
