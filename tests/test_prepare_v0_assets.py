"""Synthetic, no private data and no CUDA needed."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.model_evolution.prepare_v0_assets import (
    digest, env_versions, inventory_config, read_yaml, required_file, SHA256_RE,
)


def test_digest_is_bytes_sha(tmp_path):
    p = tmp_path / "sample.bin"
    p.write_bytes(b"abc")
    assert digest(p) == hashlib.sha256(b"abc").hexdigest()


def test_hash_is_exact_lowercase_hex():
    assert SHA256_RE.fullmatch("a" * 64)
    assert not SHA256_RE.fullmatch("A" * 64)
    assert not SHA256_RE.fullmatch("x" * 64)


def test_config_reports_unfrozen_and_missing():
    found = inventory_config({"status": "draft", "dataset": {"version": None, "manifest": None}})
    assert "experiment_protocol_not_frozen" in found
    assert "dataset_manifest_not_assigned" in found
    assert "dataset_version_not_assigned" in found


def test_config_empty_when_frozen_with_manifest():
    assert inventory_config({"status": "frozen", "dataset": {"version": "v0", "manifest": "/path/file"}}) == []


def test_reject_invalid_dataset_mapping():
    with pytest.raises(ValueError, match="mapping"):
        inventory_config({"status": "draft", "dataset": []})


def test_required_file_rejects_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        required_file(tmp_path / "missing")


def test_read_yaml_mapping_only(tmp_path):
    p = tmp_path / "a.yml"
    p.write_text("- a\n- b\n")
    with pytest.raises(ValueError, match="mapping"):
        read_yaml(p)


def test_environment_records_dependency_versions():
    versions = env_versions(Path(sys.executable), ("pytest", "package-that-does-not-exist-xyz"))
    assert versions["pytest"]
    assert versions["package-that-does-not-exist-xyz"] is None
