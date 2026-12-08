#!/usr/bin/env python3
"""Prepare a browser-based OCR review queue without accepting any labels."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import quote


REQUIRED = {"review_id", "annotation_id", "annotation_region_id", "crop_path",
            "crop_sha256", "source_transcription", "confirmed_transcription", "review_status"}
BATCH_FIELDS = ("review_id", "annotation_id", "region_id", "result_sha256",
                "crop_sha256", "confirmed_transcription", "reviewer", "reviewed_at")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows or not REQUIRED <= set(rows[0]):
        raise ValueError(f"{path} is missing OCR review columns")
    return rows


def task_index(export: Path) -> dict[str, dict]:
    tasks = json.loads(export.read_text(encoding="utf-8-sig"))
    return {task["data"]["review_id"]: task for task in tasks}


def active_annotation(task: dict) -> dict:
    annotations = [a for a in task.get("annotations", []) if not a.get("was_cancelled")]
    if len(annotations) != 1:
        raise ValueError(f"expected one active annotation for task {task.get('id')}")
    return annotations[0]


def result_hash(annotation: dict) -> str:
    encoded = json.dumps(annotation["result"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return sha256(encoded)


def prepare(current: Path, export: Path, output: Path, limit: int) -> int:
    if limit < 1:
        raise ValueError("limit must be positive")
    rows = [row for row in csv_rows(current) if row.get("review_status", "").strip().lower() != "accepted"][:limit]
    if not rows:
        raise ValueError("no unreviewed OCR rows remain")
    tasks = task_index(export)
    crop_root = current.parent
    items = []
    for row in rows:
        rid = row["review_id"]
        if rid not in tasks:
            raise ValueError(f"missing task for {rid}")
        annotation = active_annotation(tasks[rid])
        if str(annotation["id"]) != row["annotation_id"]:
            raise ValueError(f"annotation id mismatch for {rid}")
        region = row["annotation_region_id"]
        if sum(result.get("id") == region and result.get("type") == "rectanglelabels" for result in annotation["result"]) != 1:
            raise ValueError(f"missing OCR region {rid}/{region}")
        crop = crop_root / row["crop_path"]
        if not crop.is_file() or sha256(crop.read_bytes()) != row["crop_sha256"]:
            raise ValueError(f"crop hash mismatch for {rid}/{region}")
        relative = os.path.relpath(crop, output.parent).replace(os.sep, "/")
        items.append({
            "review_id": rid,
            "annotation_id": row["annotation_id"],
            "region_id": region,
            "result_sha256": result_hash(annotation),
            "crop_sha256": row["crop_sha256"],
            "crop": quote(relative, safe="/"),
            "source_transcription": row["source_transcription"],
            "confirmed_transcription": "",
        })
    output.parent.mkdir(parents=True, exist_ok=True)
    template = """<!doctype html>
<html lang='zh-CN'>
<head>
  <meta charset='utf-8'>
  <title>DateLoop OCR复核批次</title>
  <style>
    body { font-family: system-ui; margin: 20px; background: #f6f7f9; }
    .toolbar { position: sticky; top: 0; background: white; padding: 12px;
      border: 1px solid #ccd; border-radius: 8px; z-index: 2; }
    .card { display: grid; grid-template-columns: 240px 1fr; gap: 14px;
      background: white; margin: 12px 0; padding: 12px;
      border-radius: 8px; border: 1px solid #ddd; }
    .card img { max-width: 230px; max-height: 180px; object-fit: contain;
      background: #eee; }
    .hint { color: #555; }
    .warn { color: #9a4d00; }
    input[type=text] { width: min(600px, 90%); padding: 6px; }
    .buttons { margin-top: 8px; }
    button { padding: 8px 12px; margin-right: 8px; }
  </style>
</head>
<body>
  <div class='toolbar'>
    <b>OCR人工复核批次</b>
    <p class='warn'>来源转录只作提示。逐条查看裁剪图，确认包装上的原文后勾选。不要按来源文字盲填，不要改写空格、标点或大小写。</p>
    <label>复核人 <input id='reviewer' type='text'></label>
    <label>审核时间（含时区）
      <input id='reviewed_at' type='text' placeholder='2026-11-17T10:00:00+08:00'>
    </label>
    <div class='buttons'>
      <button id='download'>下载已确认 CSV</button>
      <span id='status'></span>
    </div>
  </div>
  <div id='cards'></div>
  <script>
    const items = __ITEMS__;
    const cards = document.getElementById('cards');

    for (const [index, row] of items.entries()) {
      const card = document.createElement('section');
      card.className = 'card';
      card.innerHTML = `
        <img src='${row.crop}' alt='${row.review_id}/${row.region_id}'>
        <div>
          <b>${index + 1}. ${row.review_id}/${row.region_id}</b>
          <p class='hint'>来源转录提示：<code>${escapeHtml(row.source_transcription)}</code></p>
          <label>人工确认原文<br>
            <input class='text' type='text' value=''>
          </label>
          <p><label><input class='check' type='checkbox'>
            我已对照裁剪图确认这一条
          </label></p>
        </div>`;
      cards.appendChild(card);
    }

    function escapeHtml(value) {
      return String(value).replace(/[&<>"']/g, (character) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
      }[character]));
    }

    function csvCell(value) {
      const text = String(value ?? '');
      return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
    }

    document.getElementById('download').onclick = () => {
      const reviewer = document.getElementById('reviewer').value.trim();
      const reviewedAt = document.getElementById('reviewed_at').value.trim();
      const output = [];

      document.querySelectorAll('.card').forEach((card, index) => {
        if (!card.querySelector('.check').checked) return;
        const text = card.querySelector('.text').value;
        if (!text.trim() || !reviewer || !reviewedAt) return;
        const row = items[index];
        output.push([
          row.review_id, row.annotation_id, row.region_id, row.result_sha256,
          row.crop_sha256, text, reviewer, reviewedAt
        ]);
      });

      if (!output.length) {
        document.getElementById('status').textContent = '没有可导出的完整确认行';
        return;
      }

      const csv = [__HEADER__, ...output]
        .map(row => row.map(csvCell).join(','))
        .join('\n') + '\n';
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([csv], {type: 'text/csv;charset=utf-8'}));
      link.download = 'ocr_review_batch.csv';
      link.click();
      document.getElementById('status').textContent =
        `已导出 ${output.length} 条，仍需运行 merge_ocr_reviews.py 校验`;
    };
  </script>
</body>
</html>"""
    encoded_items = json.dumps(items, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    encoded_header = json.dumps(list(BATCH_FIELDS), ensure_ascii=False, separators=(",", ":"))
    output.write_text(template.replace("__ITEMS__", encoded_items).replace("__HEADER__", encoded_header), encoding="utf-8")
    (output.parent / "manifest.json").write_text(
        json.dumps({
            "schema_version": "ocr-review-batch.v1",
            "status": "queue_only",
            "source_review": str(current),
            "detection_export": str(export),
            "rows": items,
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output.parent / "README.md").write_text(
        f"# OCR 人工复核批次\n\n本批次包含 {len(items)} 条尚未确认的裁剪。来源转录只作提示，必须逐条看图并勾选后导出 CSV。导出的 CSV 交给 `scripts/merge_ocr_reviews.py`，不要直接覆盖正式复核表。\n",
        encoding="utf-8",
    )
    return len(items)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current-ocr-review", type=Path, required=True)
    parser.add_argument("--detection-export", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    try:
        count = prepare(args.current_ocr_review, args.detection_export, args.output, args.limit)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError, csv.Error) as exc:
        parser.exit(1, f"OCR review packet failed: {exc}\n")
    print(f"{count} OCR rows written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
