"""DateLoop YOLO训练与评估入口。

记录数据版本、训练配置、代码提交和模型权重哈希。
正式实验只使用已冻结的数据版本。
"""

import argparse
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


def sha256_file(path):
    """流式计算文件SHA256，避免加载大型模型到内存。"""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_output(*args):
    return subprocess.check_output(
        ["git", *args],
        cwd=ROOT,
        text=True
    ).strip()


def resolve_path(value):
    if not value:
        return None
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def load_protocol(path):
    with open(path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    if not isinstance(config, dict):
        raise ValueError("实验配置必须是YAML对象")

    return config


def check_protocol(config):
    """检查配置与数据就绪情况，不启动模型。"""
    dataset = config.get("dataset", {})
    problems = []

    if config.get("status") != "frozen":
        problems.append("实验协议尚未冻结")

    if not dataset.get("version"):
        problems.append("缺少数据集版本")

    for key in ("manifest", "yolo_yaml"):
        path = resolve_path(dataset.get(key))
        if path is None or not path.is_file():
            problems.append(f"缺少数据文件: {key}")

    return problems


def metrics_to_dict(metrics):
    """提取可跨轮比较的检测指标。"""
    return {
        "precision": float(metrics.box.mp),
        "recall": float(metrics.box.mr),
        "map50": float(metrics.box.map50),
        "map50_95": float(metrics.box.map),
    }


def install_optimizer_step_audit(model):
    """Count real optimizer.step calls and batch/epoch callbacks during training."""
    audit = {
        "optimizer_step_count": 0,
        "optimizer_step_call_count": 0,
        "batch_end_events": 0,
        "epoch_end_events": 0,
        "batches_per_epoch": None,
        "configured_epochs": None,
        "configured_batch_size": None,
        "nominal_batch_size": None,
        "accumulate_min": None,
        "accumulate_max": None,
    }

    def on_train_start(trainer):
        audit["batches_per_epoch"] = len(trainer.train_loader)
        audit["configured_epochs"] = int(trainer.epochs)
        audit["configured_batch_size"] = int(trainer.batch_size)
        audit["nominal_batch_size"] = int(trainer.args.nbs)
        initial_accumulate = int(trainer.accumulate)
        audit["accumulate_min"] = initial_accumulate
        audit["accumulate_max"] = initial_accumulate

        original_trainer_step = trainer.optimizer_step

        def counted_trainer_step(*args, **kwargs):
            audit["optimizer_step_call_count"] += 1
            return original_trainer_step(*args, **kwargs)

        trainer.optimizer_step = counted_trainer_step

        # Count optimizer.step itself, not only trainer calls. GradScaler may
        # skip an update on non-finite gradients; this counter detects that.
        original_optimizer_apply = trainer.optimizer.step

        def counted_optimizer_apply(*args, **kwargs):
            audit["optimizer_step_count"] += 1
            return original_optimizer_apply(*args, **kwargs)

        trainer.optimizer.step = counted_optimizer_apply

    def on_train_batch_end(trainer):
        audit["batch_end_events"] += 1
        value = int(trainer.accumulate)
        audit["accumulate_min"] = min(audit["accumulate_min"], value)
        audit["accumulate_max"] = max(audit["accumulate_max"], value)

    def on_train_epoch_end(trainer):
        audit["epoch_end_events"] += 1

    model.add_callback("on_train_start", on_train_start)
    model.add_callback("on_train_batch_end", on_train_batch_end)
    model.add_callback("on_train_epoch_end", on_train_epoch_end)
    return audit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument(
        "--mode", choices=["train", "eval"], default="train"
    )
    parser.add_argument("--weights")
    parser.add_argument(
        "--split", choices=["val", "test"], default="val"
    )
    parser.add_argument("--final-test", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    config_path = resolve_path(args.config)
    config = load_protocol(config_path)
    problems = check_protocol(config)

    print("===== DATELOOP YOLO PREFLIGHT =====")
    print("Experiment:", config.get("experiment_id"))
    print("Dataset version:", config.get("dataset", {}).get("version"))
    print("Status:", config.get("status"))
    print("Problems:", problems)

    if args.check:
        print("PREFLIGHT:", "READY" if not problems else "PENDING")
        return

    if problems:
        raise RuntimeError("实验数据或协议尚未就绪")

    if args.split == "test":
        if args.mode != "eval" or not args.final_test:
            raise RuntimeError(
                "锁定测试集只能通过显式最终评价模式访问"
            )

    if args.mode == "eval" and not args.weights:
        raise ValueError("独立评价必须通过--weights指定模型")

    if git_output("status", "--porcelain"):
        raise RuntimeError("工作区不干净，请先提交代码和配置")

    from ultralytics import YOLO

    run_id = config["experiment_id"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", run_id):
        raise ValueError("experiment_id包含非法字符")

    run_dir = ROOT / "outputs/model_evolution" / run_id
    name = "train" if args.mode == "train" else f"eval_{args.split}"
    target = run_dir / name

    if target.exists():
        raise FileExistsError(
            f"实验目录已存在，禁止覆盖历史结果: {target}"
        )

    dataset = config["dataset"]
    data_yaml = resolve_path(dataset["yolo_yaml"])
    manifest = resolve_path(dataset["manifest"])

    # 所有正式实验均记录完整来源信息
    record = {
        "experiment_id": run_id,
        "mode": args.mode,
        "split": "val" if args.mode == "train" else args.split,
        "dataset_version": dataset["version"],
        "dataset_manifest_sha256": sha256_file(manifest),
        "dataset_yaml_sha256": sha256_file(data_yaml),
        "config_sha256": sha256_file(config_path),
        "git_commit": git_output("rev-parse", "HEAD"),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "running",
    }

    target.mkdir(parents=True, exist_ok=False)
    (target / "config_snapshot.yaml").write_bytes(
        config_path.read_bytes()
    )

    meta_file = target / "run_metadata.json"

    def save_record():
        meta_file.write_text(
            json.dumps(record, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

    save_record()
    training_audit = None

    try:
        train_cfg = config["training"]

        if args.mode == "train":
            model = YOLO(config["model"]["initial_weights"])
            expected_optimizer_steps = train_cfg.get("expected_optimizer_steps")
            if expected_optimizer_steps is not None:
                training_audit = install_optimizer_step_audit(model)

            model.train(
                data=str(data_yaml),
                epochs=train_cfg["epochs"],
                patience=train_cfg["patience"],
                imgsz=train_cfg["imgsz"],
                batch=train_cfg["batch"],
                workers=train_cfg["workers"],
                device=train_cfg["device"],
                seed=train_cfg["seed"],
                nbs=train_cfg.get("nbs", 64),
                warmup_epochs=train_cfg.get("warmup_epochs", 3.0),
                close_mosaic=train_cfg.get("close_mosaic", 10),
                val=train_cfg.get("val", True),
                deterministic=True,
                project=str(run_dir),
                name="train",
                exist_ok=True,
            )

            if training_audit is not None:
                expected_batches = int(
                    train_cfg.get("expected_batch_end_events", expected_optimizer_steps)
                )
                expected_epochs = int(train_cfg["epochs"])
                training_audit["expected_optimizer_steps"] = int(expected_optimizer_steps)
                training_audit["expected_batch_end_events"] = expected_batches
                training_audit["expected_epoch_end_events"] = expected_epochs
                record["training_audit"] = training_audit

                audit_errors = []
                if training_audit["optimizer_step_count"] != int(expected_optimizer_steps):
                    audit_errors.append(
                        "optimizer.apply count mismatch: "
                        f"{training_audit['optimizer_step_count']} != {expected_optimizer_steps}"
                    )
                if training_audit["optimizer_step_call_count"] != int(expected_optimizer_steps):
                    audit_errors.append(
                        "trainer optimizer-step call count mismatch: "
                        f"{training_audit['optimizer_step_call_count']} != {expected_optimizer_steps}"
                    )
                if training_audit["batch_end_events"] != expected_batches:
                    audit_errors.append(
                        "batch-end count mismatch: "
                        f"{training_audit['batch_end_events']} != {expected_batches}"
                    )
                if training_audit["epoch_end_events"] != expected_epochs:
                    audit_errors.append(
                        "epoch-end count mismatch: "
                        f"{training_audit['epoch_end_events']} != {expected_epochs}"
                    )
                expected_batches_per_epoch = int(
                    train_cfg.get("expected_batches_per_epoch", training_audit["batches_per_epoch"])
                )
                if training_audit["batches_per_epoch"] != expected_batches_per_epoch:
                    audit_errors.append(
                        "batches-per-epoch mismatch: "
                        f"{training_audit['batches_per_epoch']} != {expected_batches_per_epoch}"
                    )
                if training_audit["configured_epochs"] != expected_epochs:
                    audit_errors.append(
                        "configured epoch count mismatch: "
                        f"{training_audit['configured_epochs']} != {expected_epochs}"
                    )
                if training_audit["accumulate_min"] != 1 or training_audit["accumulate_max"] != 1:
                    audit_errors.append(
                        "gradient accumulation was not fixed at one: "
                        f"{training_audit['accumulate_min']}..{training_audit['accumulate_max']}"
                    )
                if training_audit["configured_batch_size"] != int(train_cfg["batch"]):
                    audit_errors.append("actual batch size differs from the frozen config")
                if training_audit["nominal_batch_size"] != int(train_cfg["nbs"]):
                    audit_errors.append("actual nominal batch size differs from the frozen config")

                if audit_errors:
                    raise RuntimeError("matched-step audit failed: " + "; ".join(audit_errors))

            weights = target / "weights" / "best.pt"
            if not weights.is_file():
                raise FileNotFoundError("训练完成但未找到best.pt")

            record["weights_sha256"] = sha256_file(weights)
            record["weights_path"] = str(weights)

            # 训练后仅在验证集上评价，不访问锁定测试集
            model = YOLO(str(weights))
            eval_name = "post_train_val"

        else:
            weights = resolve_path(args.weights)
            if not weights.is_file():
                raise FileNotFoundError(weights)

            record["weights_sha256"] = sha256_file(weights)
            record["weights_path"] = str(weights)
            model = YOLO(str(weights))
            eval_name = f"metrics_{args.split}"

        metrics = model.val(
            data=str(data_yaml),
            split="val" if args.mode == "train" else args.split,
            imgsz=train_cfg["imgsz"],
            batch=train_cfg["batch"],
            device=train_cfg["device"],
            project=str(target),
            name=eval_name,
            exist_ok=False,
        )

        record["metrics"] = metrics_to_dict(metrics)
        record["status"] = "completed"
        record["finished_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        save_record()
        print(json.dumps(record["metrics"], indent=2))
        print("YOLO RUN: PASS")

    except Exception as exc:
        if training_audit is not None:
            record["training_audit"] = training_audit
        record["status"] = "failed"
        record["error"] = str(exc)
        save_record()
        raise


if __name__ == "__main__":
    main()
