import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.build_evidence import (
    build_evidence,
)
from scripts.model_evolution.verify_artifacts import (
    sha256_file,
    verify_evidence,
)


@pytest.fixture
def sample(tmp_path):
    manifest = tmp_path / "manifest.json"
    config = tmp_path / "config.yaml"
    model = tmp_path / "best.pt"
    metadata = tmp_path / "run_metadata.json"

    manifest.write_text('{"version":"test"}')
    config.write_text("status: frozen\n")
    model.write_bytes(b"synthetic-model")

    record = {
        "status": "completed",
        "dataset_version": "synthetic-v0",
        "git_commit": "a" * 40,
        "dataset_manifest_sha256": sha256_file(manifest),
        "config_sha256": sha256_file(config),
        "weights_sha256": sha256_file(model),
    }

    metadata.write_text(json.dumps(record))

    return metadata, manifest, config, model, tmp_path


def test_yolo_evidence(sample):
    metadata, manifest, config, model, root = sample

    evidence = build_evidence(
        metadata, manifest, config, model, root
    )

    assert len(verify_evidence(evidence, root)) == 4


def test_ocr_evidence(sample):
    metadata, manifest, config, model, root = sample

    record = json.loads(metadata.read_text())

    record["manifest_sha256"] = record.pop(
        "dataset_manifest_sha256"
    )

    record["best_weights_sha256"] = record.pop(
        "weights_sha256"
    )

    metadata.write_text(json.dumps(record))

    evidence = build_evidence(
        metadata, manifest, config, model, root
    )

    assert len(verify_evidence(evidence, root)) == 4


def test_detects_modified_model(sample):
    metadata, manifest, config, model, root = sample
    model.write_bytes(b"tampered-model")

    with pytest.raises(ValueError, match="model"):
        build_evidence(
            metadata, manifest, config, model, root
        )


def test_rejects_incomplete_run(sample):
    metadata, manifest, config, model, root = sample
    record = json.loads(metadata.read_text())
    record["status"] = "running"
    metadata.write_text(json.dumps(record))

    with pytest.raises(ValueError, match="已完成"):
        build_evidence(
            metadata, manifest, config, model, root
        )


def test_detects_modified_manifest(sample):
    metadata, manifest, config, model, root = sample
    manifest.write_text('{"version":"modified"}')

    with pytest.raises(ValueError, match="dataset_manifest"):
        build_evidence(
            metadata, manifest, config, model, root
        )


def test_rejects_outside_project(sample):
    metadata, manifest, config, model, root = sample

    outside = root.parent / "outside-model.bin"
    outside.write_bytes(b"outside")

    with pytest.raises(ValueError, match="项目根目录之外"):
        build_evidence(
            metadata, manifest, config, outside, root
        )
