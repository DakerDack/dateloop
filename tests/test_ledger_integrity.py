"""统一账本与文件完整性校验的集成测试。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.ledger import (
    verify_entry_evidence,
    register_verified_entry,
)
from scripts.model_evolution.verify_artifacts import sha256_file


@pytest.fixture
def sample(tmp_path):
    # 以下数据仅用于测试，不是真实实验结果
    names = {
        "dataset_manifest": "manifest.json",
        "train_config": "config.yaml",
        "model": "best.pt",
        "source_run_metadata": "run_metadata.json",
    }

    files = {}

    for role, filename in names.items():
        path = tmp_path / filename
        path.write_bytes(role.encode("utf-8"))

        files[role] = {
            "path": filename,
            "sha256": sha256_file(path),
        }

    evidence = {
        "schema_version": "0.1",
        "files": files,
    }

    entry = {
        "schema_version": "0.1",
        "run_id": "synthetic-v0-yolo",
        "task": "yolo",
        "round_id": "V0",
        "strategy": "baseline",
        "status": "completed",
        "dataset_version": "synthetic-only",
        "new_samples": 0,
        "code_commit": "a" * 40,
        "model_version": "synthetic-model",
        "eval_split": "val",
        "evaluated_samples": 10,
        "metrics": {
            "map50": 0.8,
            "map50_95": 0.5,
        },
        "dataset_manifest_sha256": files[
            "dataset_manifest"
        ]["sha256"],
        "train_config_sha256": files[
            "train_config"
        ]["sha256"],
        "model_sha256": files["model"]["sha256"],
        "source_run_metadata_sha256": files[
            "source_run_metadata"
        ]["sha256"],
    }

    return entry, evidence, tmp_path


def test_integrity_pass(sample):
    entry, evidence, root = sample

    result = verify_entry_evidence(entry, evidence, root)

    assert len(result) == 4


def test_detects_modified_model(sample):
    entry, evidence, root = sample

    (root / "best.pt").write_bytes(b"modified")

    with pytest.raises(ValueError, match="哈希不匹配"):
        verify_entry_evidence(entry, evidence, root)


def test_detects_ledger_evidence_mismatch(sample):
    entry, evidence, root = sample

    entry["model_sha256"] = "f" * 64

    with pytest.raises(ValueError, match="账本哈希"):
        verify_entry_evidence(entry, evidence, root)


def test_verified_registration(sample):
    entry, evidence, root = sample

    destination = register_verified_entry(
        entry, evidence, root / "ledger", root
    )

    stored = json.loads(destination.read_text(encoding="utf-8"))

    assert stored["artifact_evidence"] == evidence
    assert stored["run_id"] == entry["run_id"]


def test_duplicate_registration_rejected(sample):
    entry, evidence, root = sample
    registry = root / "ledger"

    register_verified_entry(entry, evidence, registry, root)

    with pytest.raises(FileExistsError):
        register_verified_entry(entry, evidence, registry, root)


def test_cli_rejects_registration_without_evidence(sample):
    entry, _, root = sample
    input_path = root / "entry.json"
    input_path.write_text(json.dumps(entry), encoding="utf-8")

    registry = root / "ledger"

    process = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/model_evolution/ledger.py"),
            "--input", str(input_path),
            "--registry", str(registry),
        ],
        capture_output=True,
        text=True,
    )

    assert process.returncode != 0
    assert not (registry / f"{entry['run_id']}.json").exists()
