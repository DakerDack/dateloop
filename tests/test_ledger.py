import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.ledger import (
    validate_entry,
    register_entry,
)


def sample_entry():
    """仅用于单元测试的合成记录，非实验结果。"""
    return {
        "schema_version": "0.1",
        "run_id": "unit-test-v0-yolo",
        "task": "yolo",
        "round_id": "V0",
        "strategy": "baseline",
        "status": "completed",
        "dataset_version": "synthetic-dataset",
        "new_samples": 0,
        "dataset_manifest_sha256": "a" * 64,
        "train_config_sha256": "b" * 64,
        "code_commit": "c" * 40,
        "model_version": "synthetic-model",
        "model_sha256": "d" * 64,
        "source_run_metadata_sha256": "e" * 64,
        "eval_split": "val",
        "evaluated_samples": 10,
        "metrics": {
            "map50": 0.8,
            "map50_95": 0.5,
        },
    }


def test_valid_entry():
    assert validate_entry(sample_entry())["round_id"] == "V0"


def test_reject_incomplete_experiment():
    entry = sample_entry()
    entry["status"] = "running"

    with pytest.raises(ValueError):
        validate_entry(entry)


def test_reject_invalid_hash():
    entry = sample_entry()
    entry["model_sha256"] = "invalid"

    with pytest.raises(ValueError):
        validate_entry(entry)


def test_reject_invalid_metric():
    entry = sample_entry()
    entry["metrics"]["map50"] = 1.5

    with pytest.raises(ValueError):
        validate_entry(entry)


def test_reject_wrong_round_strategy():
    entry = sample_entry()
    entry["round_id"] = "V1"

    with pytest.raises(ValueError):
        validate_entry(entry)


def test_register_without_overwrite(tmp_path):
    entry = sample_entry()
    path = register_entry(entry, tmp_path)

    assert path.exists()

    with pytest.raises(FileExistsError):
        register_entry(entry, tmp_path)
