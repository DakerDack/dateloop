"""DateLoop PaddleOCR训练入口。

基于固定版本的PaddleOCR源码执行训练。
正式运行前要求数据、预训练权重和实验协议全部就绪。
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "third_party/PaddleOCR"

PINNED_COMMIT = (
    "b03f46425e8ff4442b268ce449e3eef758146cd4"
)


def resolve_path(value):
    """将项目相对路径转换为绝对路径。"""
    if not value:
        return None

    path = Path(value)
    if path.is_absolute():
        return path.resolve()

    return (ROOT / path).resolve()


def sha256_file(path):
    """计算文件SHA256。"""
    h = hashlib.sha256()

    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)

    return h.hexdigest()


def git_output(directory, *arguments):
    return subprocess.check_output(
        ["git", "-C", str(directory), *arguments],
        text=True
    ).strip()


def load_config(path):
    with Path(path).open(encoding="utf-8") as f:
        config = yaml.safe_load(f)

    if not isinstance(config, dict):
        raise ValueError("实验配置必须是YAML对象")

    return config


def check_protocol(config):
    """只检查前置条件，不进行模型加载或训练。"""
    problems = []

    dataset = config.get("dataset") or {}
    model = config.get("model") or {}

    if config.get("status") != "frozen":
        problems.append("实验协议尚未冻结")

    if not dataset.get("version"):
        problems.append("缺少数据版本")

    for field in ("manifest", "train_list", "val_list"):
        path = resolve_path(dataset.get(field))

        if path is None or not path.is_file():
            problems.append(f"缺少数据文件: {field}")

    data_dir = resolve_path(dataset.get("data_dir"))

    if data_dir is None or not data_dir.is_dir():
        problems.append("缺少OCR数据目录")

    weights = resolve_path(model.get("pretrained_weights"))

    if weights is None or not weights.is_file():
        problems.append("缺少OCR训练预训练权重")

    source_config = SOURCE / (
        model.get("source_config")
        or "configs/rec/PP-OCRv5/PP-OCRv5_mobile_rec.yml"
    )

    if not source_config.is_file():
        problems.append("缺少PaddleOCR官方训练配置")

    try:
        commit = git_output(SOURCE, "rev-parse", "HEAD")
        if commit != PINNED_COMMIT:
            problems.append("PaddleOCR源码版本与锁定版本不符")
    except (OSError, subprocess.CalledProcessError):
        problems.append("无法获取PaddleOCR源码提交ID")

    training = config.get("training") or {}

    for field in ("epochs", "batch_size", "eval_batch_size"):
        value = training.get(field)

        if type(value) is not int or value <= 0:
            problems.append(f"无效训练参数: {field}")

    return problems


def build_training_config(config, output_dir):
    """在官方配置基础上生成本次训练的完整配置。"""
    source_config = SOURCE / config["model"]["source_config"]
    official = load_config(source_config)

    dataset = config["dataset"]
    training = config["training"]

    data_dir = resolve_path(dataset["data_dir"])

    official["Global"]["use_gpu"] = True
    official["Global"]["distributed"] = False
    official["Global"]["seed"] = training["seed"]
    official["Global"]["epoch_num"] = training["epochs"]

    official["Global"]["pretrained_model"] = str(
        resolve_path(config["model"]["pretrained_weights"])
    )

    official["Global"]["save_model_dir"] = str(
        output_dir / "weights"
    )

    # 每轮至少安排一次验证，避免小样本训练不产生最佳权重。
    official["Global"]["eval_batch_step"] = [0, 1]
    official["Global"]["eval_batch_epoch"] = 1
    official["Global"]["save_epoch_step"] = training["epochs"]

    official["Train"]["dataset"]["data_dir"] = str(data_dir)
    official["Eval"]["dataset"]["data_dir"] = str(data_dir)

    official["Train"]["dataset"]["label_file_list"] = [
        str(resolve_path(dataset["train_list"]))
    ]

    official["Eval"]["dataset"]["label_file_list"] = [
        str(resolve_path(dataset["val_list"]))
    ]

    official["Train"]["sampler"]["first_bs"] = (
        training["batch_size"]
    )

    official["Train"]["loader"]["batch_size_per_card"] = (
        training["batch_size"]
    )

    official["Train"]["loader"]["num_workers"] = (
        training["workers"]
    )

    official["Eval"]["loader"]["batch_size_per_card"] = (
        training["eval_batch_size"]
    )

    official["Eval"]["loader"]["num_workers"] = (
        training["workers"]
    )

    # 保留官方字符字典，防止无意中改变输出类别。
    dictionary = (
        SOURCE / official["Global"]["character_dict_path"]
    ).resolve()

    if not dictionary.is_file():
        raise FileNotFoundError(dictionary)

    official["Global"]["character_dict_path"] = str(dictionary)

    return official


def train(config, config_path):
    """启动官方训练，并保存完整实验记录。"""
    problems = check_protocol(config)

    if problems:
        raise RuntimeError("前置检查未通过: " + "; ".join(problems))

    if git_output(ROOT, "status", "--porcelain"):
        raise RuntimeError("Git工作区不干净，禁止正式训练")

    run_id = config["experiment_id"]

    if not re.fullmatch(r"[A-Za-z0-9_.-]+", run_id):
        raise ValueError("experiment_id包含非法字符")

    output_dir = (
        ROOT / "outputs/model_evolution" / run_id / "ocr"
    )

    if output_dir.exists():
        raise FileExistsError(
            f"实验目录已存在，不能覆盖: {output_dir}"
        )

    output_dir.mkdir(parents=True)

    resolved = build_training_config(config, output_dir)
    resolved_path = output_dir / "resolved_config.yml"

    resolved_path.write_text(
        yaml.safe_dump(
            resolved,
            allow_unicode=True,
            sort_keys=False
        ),
        encoding="utf-8"
    )

    record = {
        "experiment_id": run_id,
        "dataset_version": config["dataset"]["version"],
        "git_commit": git_output(ROOT, "rev-parse", "HEAD"),
        "paddleocr_source_commit": PINNED_COMMIT,
        "config_sha256": sha256_file(config_path),
        "resolved_config_sha256": sha256_file(resolved_path),
        "manifest_sha256": sha256_file(
            resolve_path(config["dataset"]["manifest"])
        ),
        "train_list_sha256": sha256_file(
            resolve_path(config["dataset"]["train_list"])
        ),
        "val_list_sha256": sha256_file(
            resolve_path(config["dataset"]["val_list"])
        ),
        "pretrained_weights_sha256": sha256_file(
            resolve_path(config["model"]["pretrained_weights"])
        ),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "running"
    }

    metadata_path = output_dir / "run_metadata.json"

    def save_record():
        metadata_path.write_text(
            json.dumps(record, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

    save_record()

    command = [
        sys.executable,
        "tools/train.py",
        "-c",
        str(resolved_path),
    ]

    log_path = output_dir / "training_stdout.log"

    try:
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                command,
                cwd=SOURCE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1
            )

            for line in process.stdout:
                print(line, end="", flush=True)
                log.write(line)

            returncode = process.wait()

        if returncode != 0:
            raise RuntimeError(
                f"PaddleOCR训练失败，退出码: {returncode}"
            )

        best = (
            output_dir / "weights" / "best_accuracy.pdparams"
        )

        if not best.is_file():
            raise FileNotFoundError(
                "训练命令结束，但没有产生最佳模型权重"
            )

        record["best_weights_sha256"] = sha256_file(best)
        record["best_weights_path"] = str(best)
        record["status"] = "completed"

        print("OCR TRAINING: PASS")

    except Exception as exc:
        record["status"] = "failed"
        record["error"] = str(exc)
        raise

    finally:
        record["finished_at"] = (
            datetime.now(timezone.utc).isoformat()
        )
        save_record()


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--config", required=True)

    parser.add_argument(
        "--check",
        action="store_true",
        help="仅检查配置和数据是否就绪"
    )

    args = parser.parse_args()

    config_path = resolve_path(args.config)
    config = load_config(config_path)

    print("===== DATELOOP OCR PREFLIGHT =====")
    print("Experiment:", config.get("experiment_id"))
    print("Dataset:", config.get("dataset", {}).get("version"))

    problems = check_protocol(config)

    print("Problems:", problems)

    if args.check:
        print(
            "PREFLIGHT:",
            "READY" if not problems else "PENDING"
        )
        return

    train(config, config_path)


if __name__ == "__main__":
    main()
