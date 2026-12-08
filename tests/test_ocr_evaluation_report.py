import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.record_ocr_evaluation import (
    build_report,
)
from scripts.model_evolution.verify_artifacts import sha256_file


@pytest.fixture
def example(tmp_path):
    manifest = tmp_path / "manifest.json"
    model = tmp_path / "best.pdparams"
    metadata = tmp_path / "run_metadata.json"
    predictions = tmp_path / "predictions.jsonl"

    manifest.write_text('{"version":"synthetic"}')
    model.write_bytes(b"synthetic-weights")

    record = {
        "experiment_id": "ocr-v0-test",
        "status": "completed",
        "dataset_version": "synthetic",
        "git_commit": "a" * 40,
        "manifest_sha256": sha256_file(manifest),
        "best_weights_sha256": sha256_file(model),
    }

    metadata.write_text(json.dumps(record))

    rows = [
        {
            "sample_id": "sample-001",
            "gt_text": "2026-11-02",
            "pred_text": "202e-1l-02",
        },
        {
            "sample_id": "sample-002",
            "gt_text": "2026-11-03",
            "pred_text": "2026-11-03",
        },
    ]

    predictions.write_text(
        "\n".join(json.dumps(x) for x in rows) + "\n"
    )

    return predictions, metadata, manifest, model


def test_metrics_computed_from_predictions(example):
    report = build_report(*example)

    assert report["evaluated_samples"] == 2
    assert report["metrics"]["exact_match_accuracy"] == 0.5
    assert report["metrics"]["cer"] == pytest.approx(0.1)
    assert report["metrics"]["character_errors"] == 2


def test_modified_model_is_rejected(example):
    predictions, metadata, manifest, model = example
    model.write_bytes(b"modified")

    with pytest.raises(ValueError, match="模型权重"):
        build_report(*example)


def test_duplicate_sample_is_rejected(example):
    predictions, metadata, manifest, model = example

    content = predictions.read_text()
    first = content.splitlines()[0]
    predictions.write_text(content + first + "\n")

    with pytest.raises(ValueError, match="重复sample_id"):
        build_report(*example)


def test_test_split_requires_authorization(example):
    with pytest.raises(ValueError, match="最终评价"):
        build_report(*example, split="test")


def test_unfinished_run_is_rejected(example):
    predictions, metadata, manifest, model = example

    record = json.loads(metadata.read_text())
    record["status"] = "running"
    metadata.write_text(json.dumps(record))

    with pytest.raises(ValueError, match="尚未完成"):
        build_report(*example)


def test_modified_manifest_is_rejected(example):
    predictions, metadata, manifest, model = example
    manifest.write_text('{"version":"changed"}')

    with pytest.raises(ValueError, match="数据Manifest"):
        build_report(*example)
