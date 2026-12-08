import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.predict_ocr import (
    read_eval_list,
    sha256_file,
    verify_file,
    verify_training_metadata,
)


@pytest.fixture
def sample(tmp_path):
    images = tmp_path / "images"
    images.mkdir()

    (images / "a.png").write_bytes(b"image-a")
    (images / "b.png").write_bytes(b"image-b")

    labels = tmp_path / "val.txt"
    labels.write_text(
        "images/a.png\t2026-01-01\n"
        "images/b.png\t2026-02-02\n",
        encoding="utf-8",
    )

    return tmp_path, labels


def test_read_eval_list(sample):
    root, labels = sample
    rows = read_eval_list(labels, root)

    assert len(rows) == 2
    assert rows[0][0] == "images/a.png"
    assert rows[0][1] == "2026-01-01"


def test_duplicate_sample_rejected(sample):
    root, labels = sample
    labels.write_text(
        "images/a.png\t2026-01-01\n"
        "images/a.png\t2026-01-01\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="重复"):
        read_eval_list(labels, root)


def test_path_escape_rejected(sample):
    root, labels = sample
    labels.write_text("../outside.png\t2026-01-01\n")

    with pytest.raises(ValueError, match="越过"):
        read_eval_list(labels, root)


def test_missing_image_rejected(sample):
    root, labels = sample
    (root / "images/a.png").unlink()

    with pytest.raises(FileNotFoundError):
        read_eval_list(labels, root)


def test_model_hash_rejected(sample):
    root, labels = sample

    with pytest.raises(ValueError, match="哈希不匹配"):
        verify_file(labels, "a" * 64, "评价清单")


def test_training_metadata_verification(sample):
    root, labels = sample

    record = {
        "status": "completed",
        "best_weights_sha256": "a" * 64,
        "resolved_config_sha256": "b" * 64,
        "val_list_sha256": sha256_file(labels),
        "paddleocr_source_commit":
            "b03f46425e8ff4442b268ce449e3eef758146cd4",
    }

    metadata = root / "run_metadata.json"
    metadata.write_text(json.dumps(record))

    result = verify_training_metadata(
        metadata,
        "a" * 64,
        "b" * 64,
        sha256_file(labels),
    )

    assert result["status"] == "completed"
