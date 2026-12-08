import argparse
import json
from pathlib import Path


def edit_distance(a: str, b: str) -> int:
    """计算两个字符串的Levenshtein编辑距离。"""
    prev = list(range(len(b) + 1))

    for i, ca in enumerate(a, 1):
        curr = [i]
        for j, cb in enumerate(b, 1):
            curr.append(min(
                prev[j] + 1,
                curr[j - 1] + 1,
                prev[j - 1] + (ca != cb)
            ))
        prev = curr

    return prev[-1]


def evaluate(records):
    """使用严格原文匹配和字符错误率评价OCR。"""
    total = 0
    correct = 0
    edit_errors = 0
    total_chars = 0

    for item in records:
        gt = item["gt_text"]
        pred = item["pred_text"]

        total += 1
        correct += int(gt == pred)
        edit_errors += edit_distance(gt, pred)
        total_chars += len(gt)

    if total == 0 or total_chars == 0:
        raise ValueError("评价数据为空或没有有效真值字符")

    return {
        "samples": total,
        "exact_match_accuracy": correct / total,
        "cer": edit_errors / total_chars,
        "character_errors": edit_errors,
        "reference_characters": total_chars
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    with args.input.open(encoding="utf-8") as f:
        records = [
            json.loads(line)
            for line in f
            if line.strip()
        ]

    metrics = evaluate(records)
    result = json.dumps(metrics, indent=2, ensure_ascii=False)
    print(result)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result + "\n", encoding="utf-8")
