import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.run_ocr import (
    load_config,
    check_protocol,
    sha256_file,
)


def test_draft_protocol_is_pending():
    config = load_config(
        ROOT / "configs/experiments/ocr_v0_draft.yaml"
    )

    problems = check_protocol(config)

    assert "实验协议尚未冻结" in problems
    assert "缺少数据版本" in problems
    assert "缺少OCR训练预训练权重" in problems


def test_draft_config_is_valid_yaml():
    path = ROOT / "configs/experiments/ocr_v0_draft.yaml"

    with path.open(encoding="utf-8") as f:
        config = yaml.safe_load(f)

    assert config["experiment_id"] == "ocr-v0"
    assert config["status"] == "draft"


def test_sha256(tmp_path):
    path = tmp_path / "test.txt"
    path.write_bytes(b"abc")

    assert sha256_file(path) == (
        "ba7816bf8f01cfea414140de5dae2223"
        "b00361a396177a9cb410ff61f20015ad"
    )
