"""Build a real, immutable B→C native model package after V0 training.

Requires TWO completed training metadata records, the SAME frozen dataset ID
and manifest hash, and on-disk trained weights that match recorded SHA-256.
This is NOT a deployment/admission action and cannot package smoke checkpoints
without matching completed provenance. No overwrite, no network, no locked_test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

try:
    from .reference_pipeline import (
        PIPELINE_VERSION, CROP_PREPROCESS_VERSION, RAW_OCR_POSTPROCESS_VERSION
    )
except ImportError:
    from reference_pipeline import (
        PIPELINE_VERSION, CROP_PREPROCESS_VERSION, RAW_OCR_POSTPROCESS_VERSION
    )

MODEL_ID = re.compile(r"^mdl_[0-9A-HJKMNP-TV-Z]{26}$")
DATASET_ID = re.compile(r"^ds_[0-9A-HJKMNP-TV-Z]{26}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
PINNED_OCR_COMMIT = "b03f46425e8ff4442b268ce449e3eef758146cd4"
DETECTOR_PRE_VERSION = "b-ultralytics-letterbox-v0.1"
DETECTOR_POST_VERSION = "b-original-xyxy-detections-v0.1"
RECOGNIZER_PRE_VERSION = "b-ppocr-eval-resize-normalize-v0.1"


def file_sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def source_file(path):
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(p)
    return p


def read_record(path):
    record = json.loads(source_file(path).read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("training metadata must be a JSON object")
    return record


def check_metadata(
    *, dataset_id, detector_weights, recognizer_weights,
    recognizer_config, yolo_metadata, ocr_metadata
):
    if not DATASET_ID.fullmatch(dataset_id):
        raise ValueError("dataset_id must match C's ds_ ULID contract")
    yolo = read_record(yolo_metadata)
    ocr = read_record(ocr_metadata)
    for name, meta in (("YOLO", yolo), ("OCR", ocr)):
        if meta.get("status") != "completed":
            raise ValueError(name + " training is not completed")
        if meta.get("dataset_version") != dataset_id:
            raise ValueError(name + " dataset version mismatch")
    if yolo.get("mode") != "train" or yolo.get("split") != "val":
        raise ValueError("YOLO weights must come from real V0 training")
    if ocr.get("paddleocr_source_commit") != PINNED_OCR_COMMIT:
        raise ValueError("PaddleOCR training source revision mismatch")
    h1 = yolo.get("dataset_manifest_sha256")
    h2 = ocr.get("manifest_sha256")
    if not isinstance(h1, str) or not SHA256.fullmatch(h1) or h1 != h2:
        raise ValueError("YOLO and OCR dataset manifests differ")
    metrics = yolo.get("metrics")
    if not isinstance(metrics, dict) or "map50" not in metrics or "map50_95" not in metrics:
        raise ValueError("YOLO lacks real validation metrics")
    import math
    for name in ("map50", "map50_95"):
        number = metrics[name]
        if type(number) not in (int, float) or not math.isfinite(number) or not 0 <= number <= 1:
            raise ValueError("invalid YOLO validation metric " + name)
    assets = (
        (detector_weights, yolo.get("weights_sha256"), "YOLO weights"),
        (recognizer_weights, ocr.get("best_weights_sha256"), "OCR weights"),
        (recognizer_config, ocr.get("resolved_config_sha256"), "OCR config"),
    )
    for path, expected, label in assets:
        if not isinstance(expected, str) or not SHA256.fullmatch(expected):
            raise ValueError(label + " has no valid provenance SHA")
        if file_sha(source_file(path)) != expected:
            raise ValueError(label + " does not match training metadata")
    return h1


def build_package(
    *, root, model_id, dataset_id, detector_weights,
    recognizer_weights, recognizer_config, dictionary,
    reference_pipeline, real_backends, environment_lock,
    yolo_metadata, ocr_metadata,
):
    root = Path(root).expanduser().resolve()
    if root.exists():
        raise FileExistsError("refuse to overwrite a model package")
    if not MODEL_ID.fullmatch(model_id):
        raise ValueError("model_id must match C's mdl_ ULID contract")
    file_map = {
        "detector_weights": ("detector/best.pt", detector_weights),
        "recognizer_weights": ("recognizer/best_accuracy.pdparams", recognizer_weights),
        "recognizer_config": ("recognizer/resolved_config.yml", recognizer_config),
        "recognizer_dictionary": ("recognizer/dictionary.txt", dictionary),
        "reference_pipeline": ("pipeline/reference_pipeline.py", reference_pipeline),
        "real_backends": ("pipeline/real_backends.py", real_backends),
        "environment_lock": ("environment.lock", environment_lock),
        "yolo_metadata": ("training/yolo_run_metadata.json", yolo_metadata),
        "ocr_metadata": ("training/ocr_run_metadata.json", ocr_metadata),
    }
    sources = {name: source_file(p) for name, (_, p) in file_map.items()}
    hashes = {name: file_sha(p) for name, p in sources.items()}
    manifest_sha = check_metadata(
        dataset_id=dataset_id, detector_weights=sources["detector_weights"],
        recognizer_weights=sources["recognizer_weights"],
        recognizer_config=sources["recognizer_config"],
        yolo_metadata=sources["yolo_metadata"], ocr_metadata=sources["ocr_metadata"],
    )
    # Validate that the model's raw-date implementation is exactly this
    # versioned B pipeline rather than a similarly named, modified file.
    packaged_code = Path(__file__).resolve().parent
    for name, src_name in (
        ("reference_pipeline", "reference_pipeline.py"),
        ("real_backends", "real_backends.py"),
    ):
        if hashes[name] != file_sha(source_file(packaged_code / src_name)):
            raise ValueError("pipeline code differs from approved B source: " + name)
    lock = sources["environment_lock"].read_text(encoding="utf-8")
    if not lock.strip():
        raise ValueError("environment.lock is empty")

    # All validation above is performed BEFORE creating a partial directory.
    root.mkdir(parents=True, exist_ok=False)
    files = {}
    for role, (relative, original) in file_map.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as output, sources[role].open("rb") as input_file:
            shutil.copyfileobj(input_file, output, 1024 * 1024)
        actual = file_sha(target)
        if actual != hashes[role]:
            raise RuntimeError("file changed while copying: " + role)
        files[role] = {"path": relative, "sha256": "sha256:" + actual,
                       "bytes": target.stat().st_size}

    manifest = {
        "schema_version": "b-native-artifact-manifest-v1",
        "status": "candidate",
        "model_id": model_id,
        "dataset_id": dataset_id,
        "dataset_manifest_sha256": "sha256:" + manifest_sha,
        "pipeline_version": PIPELINE_VERSION,
        "preprocess_version": CROP_PREPROCESS_VERSION,
        "postprocess_version": RAW_OCR_POSTPROCESS_VERSION,
        "components": [
            {"role": "detector", "runtime": "ultralytics",
             "weights_sha256": files["detector_weights"]["sha256"],
             "preprocess_version": DETECTOR_PRE_VERSION,
             "postprocess_version": DETECTOR_POST_VERSION,
             "weights_path": files["detector_weights"]["path"]},
            {"role": "recognizer", "runtime": "paddleocr",
             "weights_sha256": files["recognizer_weights"]["sha256"],
             "preprocess_version": RECOGNIZER_PRE_VERSION,
             "postprocess_version": RAW_OCR_POSTPROCESS_VERSION,
             "weights_path": files["recognizer_weights"]["path"]},
        ],
        "files": files,
        "not_admission_evidence": True,
        "deployment_approved": False,
    }
    manifest_path = root / "artifact_manifest.json"
    with manifest_path.open("x", encoding="utf-8") as out:
        json.dump(manifest, out, ensure_ascii=False, indent=2, sort_keys=True)
        out.write("\n")
    verify_package(root)
    return manifest


def verify_package(root):
    root = Path(root).expanduser().resolve()
    manifest = read_record(root / "artifact_manifest.json")
    if manifest.get("status") != "candidate":
        raise ValueError("model package must be a candidate")
    if not MODEL_ID.fullmatch(str(manifest.get("model_id", ""))):
        raise ValueError("model ID invalid")
    if not DATASET_ID.fullmatch(str(manifest.get("dataset_id", ""))):
        raise ValueError("dataset ID invalid")
    if manifest.get("pipeline_version") != PIPELINE_VERSION:
        raise ValueError("pipeline version mismatch")
    if manifest.get("preprocess_version") != CROP_PREPROCESS_VERSION:
        raise ValueError("crop preprocess version mismatch")
    if manifest.get("postprocess_version") != RAW_OCR_POSTPROCESS_VERSION:
        raise ValueError("OCR postprocess version mismatch")
    files = manifest.get("files")
    required = {
        "detector_weights", "recognizer_weights", "recognizer_config",
        "recognizer_dictionary", "reference_pipeline", "real_backends",
        "environment_lock", "yolo_metadata", "ocr_metadata",
    }
    if not isinstance(files, dict) or set(files) != required:
        raise ValueError("incomplete artifact manifest files")
    for name, record in files.items():
        if not isinstance(record, dict):
            raise ValueError("invalid file record")
        rel = Path(record.get("path", ""))
        if rel.is_absolute() or ".." in rel.parts or not str(rel) or str(rel) == ".":
            raise ValueError("unsafe package file path")
        src = (root / rel).resolve()
        if not src.is_relative_to(root) or not src.is_file():
            raise ValueError("package file missing or escapes root")
        expected = record.get("sha256")
        if not isinstance(expected, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", expected):
            raise ValueError("invalid package SHA256")
        if "sha256:" + file_sha(src) != expected:
            raise ValueError("package file modified: " + name)
        if src.stat().st_size != record.get("bytes"):
            raise ValueError("package file size mismatch: " + name)
    comps = manifest.get("components")
    if not isinstance(comps, list) or len(comps) != 2:
        raise ValueError("exactly two model components required")
    by_role = {item["role"]: item for item in comps if isinstance(item, dict) and "role" in item}
    if set(by_role) != {"detector", "recognizer"}:
        raise ValueError("invalid model roles")
    for role, file_role, runtime, pre, post in (
        ("detector", "detector_weights", "ultralytics",
         DETECTOR_PRE_VERSION, DETECTOR_POST_VERSION),
        ("recognizer", "recognizer_weights", "paddleocr",
         RECOGNIZER_PRE_VERSION, RAW_OCR_POSTPROCESS_VERSION),
    ):
        c = by_role[role]
        if (c.get("runtime") != runtime
            or c.get("weights_sha256") != files[file_role]["sha256"]
            or c.get("weights_path") != files[file_role]["path"]
            or c.get("preprocess_version") != pre
            or c.get("postprocess_version") != post):
            raise ValueError("model component metadata mismatch: " + role)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, help="verify an existing package without modifying it")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--model-id")
    parser.add_argument("--dataset-id")
    for name in (
        "detector-weights", "recognizer-weights", "recognizer-config",
        "dictionary", "reference-pipeline", "real-backends",
        "environment-lock", "yolo-metadata", "ocr-metadata",
    ):
        parser.add_argument("--" + name)
    args = parser.parse_args()
    if args.verify:
        verify_package(args.verify)
        print("NATIVE ARTIFACT INTEGRITY: PASS")
        return
    keys = (
        "out", "model_id", "dataset_id", "detector_weights",
        "recognizer_weights", "recognizer_config", "dictionary",
        "reference_pipeline", "real_backends", "environment_lock",
        "yolo_metadata", "ocr_metadata",
    )
    missing = [key for key in keys if not getattr(args, key)]
    if missing:
        parser.error("required for package creation: " + ", ".join(missing))
    build_package(
        root=args.out, model_id=args.model_id, dataset_id=args.dataset_id,
        detector_weights=args.detector_weights,
        recognizer_weights=args.recognizer_weights,
        recognizer_config=args.recognizer_config,
        dictionary=args.dictionary,
        reference_pipeline=args.reference_pipeline,
        real_backends=args.real_backends,
        environment_lock=args.environment_lock,
        yolo_metadata=args.yolo_metadata, ocr_metadata=args.ocr_metadata,
    )
    print("NATIVE ARTIFACT PACKAGE: PASS (candidate only, not admitted)")


if __name__ == "__main__":
    main()
