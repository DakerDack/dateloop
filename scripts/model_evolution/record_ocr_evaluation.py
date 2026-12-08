"""从逐样本OCR预测生成可追溯评价报告。"""

import argparse
import hashlib
import hmac
import json
import re
from pathlib import Path

try:
    from .eval_text import evaluate
    from .verify_artifacts import sha256_file
except ImportError:
    from eval_text import evaluate
    from verify_artifacts import sha256_file


def get_hash(record, names):
    found = [name for name in names if name in record]

    if len(found) != 1:
        raise ValueError(f"哈希字段缺失或不唯一: {names}")

    value = record[found[0]]

    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9a-fA-F]{64}", value
    ):
        raise ValueError(f"无效SHA256: {found[0]}")

    return value.lower()


def check_hash(path, expected, role):
    actual = sha256_file(path)

    if not hmac.compare_digest(actual, expected):
        raise ValueError(f"{role}哈希与训练记录不一致")

    return actual


def read_predictions(path):
    records = []
    seen = set()

    with Path(path).open(encoding="utf-8") as f:
        for line_number, line in enumerate(f, 1):
            if not line.strip():
                continue

            item = json.loads(line)

            if not isinstance(item, dict):
                raise ValueError(f"第{line_number}行不是对象")

            sample_id = item.get("sample_id")
            gt = item.get("gt_text")
            pred = item.get("pred_text")

            if not isinstance(sample_id, str) or not sample_id:
                raise ValueError("sample_id必须是非空字符串")

            if sample_id in seen:
                raise ValueError(f"重复sample_id: {sample_id}")

            if not isinstance(gt, str) or not gt:
                raise ValueError(f"{sample_id}缺少有效真值")

            if not isinstance(pred, str):
                raise ValueError(f"{sample_id}预测必须是字符串")

            seen.add(sample_id)
            records.append(item)

    if not records:
        raise ValueError("预测文件没有有效样本")

    return records


def build_report(
    predictions,
    metadata,
    manifest,
    model,
    split="val",
    final_test=False,
):
    if split not in ("val", "test"):
        raise ValueError("只允许val或test评价")

    if split == "test" and not final_test:
        raise ValueError("锁定测试集需要显式最终评价授权")

    metadata_path = Path(metadata)
    manifest_path = Path(manifest)
    model_path = Path(model)
    predictions_path = Path(predictions)

    record = json.loads(
        metadata_path.read_text(encoding="utf-8")
    )

    if record.get("status") != "completed":
        raise ValueError("训练记录尚未完成")

    dataset_version = record.get("dataset_version")
    if not isinstance(dataset_version, str) or not dataset_version:
        raise ValueError("缺少数据版本")

    commit = record.get("git_commit")
    if not isinstance(commit, str) or not re.fullmatch(
        r"[0-9a-fA-F]{40}", commit
    ):
        raise ValueError("缺少完整Git提交ID")

    expected_manifest = get_hash(
        record,
        ("manifest_sha256", "dataset_manifest_sha256"),
    )
    expected_model = get_hash(
        record,
        ("best_weights_sha256", "weights_sha256"),
    )

    manifest_hash = check_hash(
        manifest_path, expected_manifest, "数据Manifest"
    )
    model_hash = check_hash(
        model_path, expected_model, "模型权重"
    )

    samples = read_predictions(predictions_path)
    metrics = evaluate(samples)

    return {
        "schema_version": "0.1",
        "task": "ocr",
        "status": "completed",
        "experiment_id": record.get("experiment_id"),
        "dataset_version": dataset_version,
        "code_commit": commit,
        "eval_split": split,
        "evaluated_samples": metrics["samples"],
        "metrics": {
            "exact_match_accuracy": metrics[
                "exact_match_accuracy"
            ],
            "cer": metrics["cer"],
            "character_errors": metrics["character_errors"],
            "reference_characters": metrics[
                "reference_characters"
            ],
        },
        "dataset_manifest_sha256": manifest_hash,
        "model_sha256": model_hash,
        "predictions_sha256": sha256_file(
            predictions_path
        ),
        "source_run_metadata_sha256": sha256_file(
            metadata_path
        ),
        "evaluation_type": "offline_predictions",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--predictions", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument(
        "--split", choices=["val", "test"], default="val"
    )
    parser.add_argument("--final-test", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    report = build_report(
        predictions=args.predictions,
        metadata=args.metadata,
        manifest=args.manifest,
        model=args.model,
        split=args.split,
        final_test=args.final_test,
    )

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    # 禁止覆盖历史评价记录
    with output.open("x", encoding="utf-8") as f:
        json.dump(
            report,
            f,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        f.write("\n")

    print(json.dumps(
        report["metrics"], indent=2, ensure_ascii=False
    ))
    print("OCR EVALUATION REPORT: PASS")
    print("SAVED:", output)


if __name__ == "__main__":
    main()
