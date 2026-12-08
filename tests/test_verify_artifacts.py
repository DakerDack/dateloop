import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.verify_artifacts import (
    sha256_file,
    verify_evidence,
)


def make_evidence(root):
    files = {}

    names = {
        "dataset_manifest": "manifest.json",
        "train_config": "train.yaml",
        "model": "best.bin",
        "source_run_metadata": "run.json",
    }

    for role, filename in names.items():
        path = root / filename
        path.write_bytes(role.encode("utf-8"))

        files[role] = {
            "path": filename,
            "sha256": sha256_file(path),
        }

    return {
        "schema_version": "0.1",
        "files": files,
    }


def test_valid_evidence(tmp_path):
    evidence = make_evidence(tmp_path)
    result = verify_evidence(evidence, tmp_path)

    assert len(result) == 4


def test_detects_modified_model(tmp_path):
    evidence = make_evidence(tmp_path)

    (tmp_path / "best.bin").write_bytes(b"modified")

    with pytest.raises(ValueError, match="哈希不匹配"):
        verify_evidence(evidence, tmp_path)


def test_detects_missing_file(tmp_path):
    evidence = make_evidence(tmp_path)

    (tmp_path / "manifest.json").unlink()

    with pytest.raises(FileNotFoundError):
        verify_evidence(evidence, tmp_path)


def test_rejects_invalid_hash(tmp_path):
    evidence = make_evidence(tmp_path)
    evidence["files"]["model"]["sha256"] = "invalid"

    with pytest.raises(ValueError):
        verify_evidence(evidence, tmp_path)


def test_rejects_path_escape(tmp_path):
    evidence = make_evidence(tmp_path)
    evidence["files"]["model"]["path"] = "../outside.bin"

    with pytest.raises(ValueError, match="越过"):
        verify_evidence(evidence, tmp_path)


def test_rejects_missing_role(tmp_path):
    evidence = make_evidence(tmp_path)
    del evidence["files"]["model"]

    with pytest.raises(ValueError):
        verify_evidence(evidence, tmp_path)
