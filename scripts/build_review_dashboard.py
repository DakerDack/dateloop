#!/usr/bin/env python3
"""Build a local, read-only index for A's review queues."""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path


def latest_report(review_dir: Path, prefix: str) -> Path:
    candidates = sorted(review_dir.glob(f"{prefix}_*.json"))
    if not candidates:
        raise FileNotFoundError(f"no report matching {prefix}_*.json")
    return candidates[-1]


def build(review_dir: Path, output: Path) -> None:
    blocker_path = latest_report(review_dir, "a_downstream_blocker_audit")
    readiness_path = latest_report(review_dir, "review_readiness")
    queue_path = latest_report(review_dir, "review_queue_validation")
    requirements_path = latest_report(review_dir, "A_requirements_audit")
    blockers = json.loads(blocker_path.read_text(encoding="utf-8"))
    readiness = json.loads(readiness_path.read_text(encoding="utf-8"))
    counts = blockers["counts"]
    rows = "".join(
        f"<tr><th>{html.escape(item['id'])}</th><td>{html.escape(item['owner'])}</td>"
        f"<td>{html.escape(item['evidence'])}</td><td>{html.escape(item['next_action'])}</td></tr>"
        for item in blockers["blockers"]
    )
    output.write_text(
        f"""<!doctype html><meta charset='utf-8'><title>DateLoop A 组复核总入口</title>
<style>body{{font-family:system-ui;max-width:1100px;margin:24px auto;padding:0 16px;background:#f6f7f9}}section{{background:#fff;border:1px solid #ccd3df;border-radius:8px;padding:16px;margin:14px 0}}table{{width:100%;border-collapse:collapse}}th,td{{border-bottom:1px solid #e1e5eb;text-align:left;padding:8px;vertical-align:top}}.metric{{display:inline-block;min-width:170px;margin:6px;padding:10px;background:#eef4ff;border-radius:6px}}.warn{{color:#8a3d00}}a{{color:#0645ad}}</style>
<h1>DateLoop A 组复核总入口</h1><p class='warn'><b>只读入口：</b>source prediction、来源转录和 provisional 分组不能作为人工真值。只有人工逐条确认并经过校验脚本的 CSV 才能进入正式数据集。</p>
<section><h2>当前计数</h2><div class='metric'>检测确认：{counts['detection_accepted']}/{counts['detection_images']}</div><div class='metric'>正式分组：{counts['groups_confirmed']}/{counts['groups']}</div><div class='metric'>OCR确认：{counts['ocr_accepted']}/{counts['ocr_crops']}</div><div class='metric'>候选池：{counts['candidate_pool_rows']} 条</div><p>Review readiness：<b>{html.escape(str(readiness['ready']).lower())}</b></p></section>
<section><h2>复核页面</h2><ul><li><a href='detection_batch_001_20261116/index.html'>检测框人工复核（100 张）</a></li><li><a href='ocr_batch_001_20261117/index.html'>OCR文字人工复核（100 条）</a></li><li><a href='http://127.0.0.1:8080'>Label Studio 主项目</a></li></ul></section>
<section><h2>阻塞与解阻动作</h2><table><tr><th>阻塞</th><th>负责人</th><th>证据</th><th>下一步</th></tr>{rows}</table></section>
<section><h2>校验与说明</h2><ul><li><a href='{html.escape(readiness_path.name)}'>最新 review readiness JSON</a></li><li><a href='{html.escape(queue_path.name)}'>复核队列校验 JSON</a></li><li><a href='{html.escape(blocker_path.name)}'>下游阻塞审计 JSON</a></li><li><a href='{html.escape(requirements_path.name)}'>A 组要求审计 JSON</a></li><li><a href='../../docs/A组数据准备状态.md'>A 组状态说明</a></li></ul><p>人工复核完成后，检测结果使用 review_detection_batch.py merge，OCR结果使用 merge_ocr_reviews.py；两者均会验证标注 ID、结果哈希、裁剪哈希和审核时间。</p></section>
""", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-dir", type=Path, default=Path("data/review"))
    parser.add_argument("--output", type=Path, default=Path("data/review/index.html"))
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    build(args.review_dir, args.output)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
