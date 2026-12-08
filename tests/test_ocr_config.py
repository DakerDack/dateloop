"""PaddleOCR v3.7.0训练配置兼容性测试。"""

import copy
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.run_ocr import (
    SOURCE,
    build_training_config,
    load_config,
)


CONFIG_PATH = ROOT / "configs/experiments/ocr_v0_draft.yaml"


def make_test_config(tmp_path):
    """生成仅用于测试的临时配置，不需要真实数据。"""
    cfg = copy.deepcopy(load_config(CONFIG_PATH))

    cfg["dataset"].update({
        "version": "synthetic-test",
        "data_dir": str(tmp_path / "images"),
        "train_list": str(tmp_path / "train.txt"),
        "val_list": str(tmp_path / "val.txt"),
    })

    cfg["model"]["pretrained_weights"] = str(
        tmp_path / "pretrained.pdparams"
    )

    return cfg


def test_official_source_config_exists():
    cfg = load_config(CONFIG_PATH)
    source = SOURCE / cfg["model"]["source_config"]

    assert source.is_file()

    official = load_config(source)

    assert official["Global"]["model_name"] == (
        "PP-OCRv5_mobile_rec"
    )

    assert official["Train"]["dataset"]["name"] == (
        "MultiScaleDataSet"
    )


def test_resolved_config_preserves_architecture(tmp_path):
    cfg = make_test_config(tmp_path)

    resolved = build_training_config(
        cfg,
        tmp_path / "experiment",
    )

    official = load_config(
        SOURCE / cfg["model"]["source_config"]
    )

    assert resolved["Architecture"] == official["Architecture"]
    assert resolved["PostProcess"] == official["PostProcess"]
    assert resolved["Loss"] == official["Loss"]

    assert resolved["Global"]["distributed"] is False
    assert resolved["Global"]["epoch_num"] == 30

    dictionary = Path(
        resolved["Global"]["character_dict_path"]
    )

    assert dictionary.is_file()
    assert dictionary.is_absolute()


def test_batch_and_dataset_overrides(tmp_path):
    cfg = make_test_config(tmp_path)

    resolved = build_training_config(
        cfg,
        tmp_path / "experiment",
    )

    assert resolved["Train"]["sampler"]["first_bs"] == 8

    assert (
        resolved["Train"]["loader"]["batch_size_per_card"]
        == 8
    )

    assert (
        resolved["Eval"]["loader"]["batch_size_per_card"]
        == 8
    )

    assert resolved["Train"]["dataset"]["label_file_list"] == [
        str(tmp_path / "train.txt")
    ]

    assert resolved["Eval"]["dataset"]["label_file_list"] == [
        str(tmp_path / "val.txt")
    ]

    assert resolved["Global"]["eval_batch_epoch"] == 1


def test_generated_yaml_roundtrip(tmp_path):
    cfg = make_test_config(tmp_path)

    resolved = build_training_config(
        cfg,
        tmp_path / "experiment",
    )

    output = tmp_path / "resolved.yml"

    output.write_text(
        yaml.safe_dump(resolved, sort_keys=False),
        encoding="utf-8",
    )

    restored = load_config(output)

    assert restored == resolved
