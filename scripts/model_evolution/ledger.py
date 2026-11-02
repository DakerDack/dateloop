"""DateLoop统一模型进化账本。

只接受已完成、具备来源校验信息的真实评价记录。
每个run_id只能登记一次，禁止覆盖历史实验。
"""

import argparse
import hmac
import json
import math
import re
from pathlib import Path

SCHEMA_VERSION = "0.1"

REQUIRED_METRICS = {
    "yolo": ("map50", "map50_95"),
    "ocr": ("exact_match_accuracy", "cer"),
}

STRATEGIES = {
    "baseline",
    "random",
    "feedback_uncertainty_diversity",
}

SHA256_FIELDS = (
    "dataset_manifest_sha256",
    "train_config_sha256",
    "model_sha256",
    "source_run_metadata_sha256",
)


def validate_entry(entry):
    """验证实验记录的结构、状态与指标范围。"""
    if not isinstance(entry, dict):
        raise ValueError("实验记录必须为JSON对象")

    required = (
        "schema_version", "run_id", "task",
        "round_id", "strategy", "status",
        "dataset_version", "new_samples",
        "code_commit", "model_version",
        "eval_split", "evaluated_samples",
        "metrics", *SHA256_FIELDS,
    )

    for field in required:
        if field not in entry:
            raise ValueError(f"缺少字段: {field}")

    if entry["schema_version"] != SCHEMA_VERSION:
        raise ValueError("不支持的账本版本")

    if entry["status"] != "completed":
        raise ValueError("只能登记完成的实验")

    if not isinstance(entry["run_id"], str) or not re.fullmatch(
        r"[A-Za-z0-9_.-]+", entry["run_id"]
    ):
        raise ValueError("run_id不合法")

    if entry["task"] not in REQUIRED_METRICS:
        raise ValueError("未知模型任务")

    if entry["round_id"] not in ("V0", "V1", "V2", "V3"):
        raise ValueError("无效进化轮次")

    if entry["strategy"] not in STRATEGIES:
        raise ValueError("无效选样策略")

    if entry["round_id"] == "V0":
        if entry["strategy"] != "baseline":
            raise ValueError("V0必须是共同基线")
    elif entry["strategy"] == "baseline":
        raise ValueError("进化轮次不能使用baseline策略")

    for field in ("dataset_version", "model_version"):
        if not isinstance(entry[field], str) or not entry[field].strip():
            raise ValueError(f"{field}不能为空")

    for field in SHA256_FIELDS:
        value = entry[field]
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9a-fA-F]{64}", value
        ):
            raise ValueError(f"{field}不是有效SHA256")

    commit = entry["code_commit"]
    if not isinstance(commit, str) or not re.fullmatch(
        r"[0-9a-fA-F]{40}", commit
    ):
        raise ValueError("代码提交必须是完整的40位Git SHA")

    for field in ("new_samples", "evaluated_samples"):
        value = entry[field]
        if type(value) is not int or value < 0:
            raise ValueError(f"{field}必须为非负整数")

    if entry["evaluated_samples"] == 0:
        raise ValueError("评价样本数不能为零")

    if entry["round_id"] != "V0" and entry["new_samples"] == 0:
        raise ValueError("进化轮次必须有新增样本")

    if entry["eval_split"] not in ("val", "test"):
        raise ValueError("评价集必须是val或test")

    metrics = entry["metrics"]
    if not isinstance(metrics, dict):
        raise ValueError("metrics必须是对象")

    for name in REQUIRED_METRICS[entry["task"]]:
        value = metrics.get(name)

        if type(value) not in (int, float):
            raise ValueError(f"指标{name}必须是数值")

        if not math.isfinite(value):
            raise ValueError(f"指标{name}不能是NaN或无穷大")

        if name == "cer":
            if value < 0:
                raise ValueError("CER不能为负")
        elif not 0 <= value <= 1:
            raise ValueError(f"{name}必须在0到1之间")

    return entry



EVIDENCE_TO_LEDGER = {
    "dataset_manifest": "dataset_manifest_sha256",
    "train_config": "train_config_sha256",
    "model": "model_sha256",
    "source_run_metadata": "source_run_metadata_sha256",
}


def verify_entry_evidence(entry, evidence, root):
    """核验文件本身，并核对账本和证据清单中的哈希。"""
    validate_entry(entry)

    if __package__:
        from .verify_artifacts import verify_evidence
    else:
        from verify_artifacts import verify_evidence

    actual_hashes = verify_evidence(evidence, root)

    for role, ledger_field in EVIDENCE_TO_LEDGER.items():
        expected = entry[ledger_field].lower()
        actual = actual_hashes[role].lower()

        if not hmac.compare_digest(expected, actual):
            raise ValueError(
                f"账本哈希与文件证据不一致: {role}"
            )

    return actual_hashes


def register_verified_entry(entry, evidence, registry, root):
    """仅在证据核验通过后登记，并保存证据快照。"""
    verify_entry_evidence(entry, evidence, root)

    verified_entry = dict(entry)
    verified_entry["artifact_evidence"] = evidence

    return register_entry(verified_entry, registry)


def register_entry(entry, registry):
    """登记单次实验；已存在的run_id不得覆盖。"""
    validate_entry(entry)

    registry = Path(registry)
    registry.mkdir(parents=True, exist_ok=True)

    destination = registry / f"{entry['run_id']}.json"

    # x模式保证目标文件已存在时拒绝写入
    with destination.open("x", encoding="utf-8") as f:
        json.dump(
            entry, f,
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
        )
        f.write("\n")

    return destination


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument(
        "--registry",
        default="outputs/model_evolution/ledger",
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--evidence")
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parents[2]),
    )
    args = parser.parse_args()

    with Path(args.input).open(encoding="utf-8") as f:
        entry = json.load(f)

    validate_entry(entry)
    print("LEDGER SCHEMA VALIDATION: PASS")

    if not args.evidence:
        if args.check:
            print("ARTIFACT INTEGRITY: NOT CHECKED")
            return
        parser.error("正式登记必须提供--evidence")

    with Path(args.evidence).open(encoding="utf-8") as f:
        evidence = json.load(f)

    if args.check:
        verify_entry_evidence(entry, evidence, args.root)
        print("ARTIFACT INTEGRITY: PASS")
        return

    result = register_verified_entry(
        entry, evidence, args.registry, args.root
    )
    print("ARTIFACT INTEGRITY: PASS")
    print("REGISTERED:", result)


if __name__ == "__main__":
    main()
