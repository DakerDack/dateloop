# 按 Label Studio 导出刷新 OCR 裁剪

日期框移动、删除或新增后，用包含最新有效标注的 Label Studio 完整 JSON 重新生成 OCR 复核表。Python 环境需要 Pillow。

```text
python scripts/refresh_ocr_review.py --detection-export PATH_TO_EXPORT --label-studio-dir data/label_studio --previous-ocr-review data/review/ocr_review.csv --output data/review/ocr_next
```

命令从 `image_index.csv` 和同一批 Label Studio 图片读取原图，并在新目录生成 `ocr_review.csv`、`ocr_crops/` 和 `summary.json`。现有目录会保留。遇到缺失任务、重复区域、尺寸不一致、旋转或越界框时，先在 Label Studio 修正，再重新导出。

只有同一图片、同一 Label Studio 区域且裁剪像素一致时，脚本才保留该区域已确认的转录。新增或裁剪变化的区域为 `unreviewed`，已删除的区域不会进入新表。新表记录标注 ID、区域 ID、裁剪坐标和图片哈希。汇总保存导出文件的 SHA-256。

逐条核对新表中的待审文字，保留包装上实际出现的空格和分隔符。将新表与对应的裁剪目录一起用于冻结前检查，或把分组表和检测复核记录复制到新目录后，对同一份 Label Studio 导出执行预检。OCR 刷新不改变检测框人工复核记录或数据划分。

## 合并分批人工确认结果

组内回填表每行保留 `review_id`、`annotation_id`、`region_id`、`result_sha256` 和 `crop_sha256`。审核人查看对应裁剪后填写 `confirmed_transcription`、`reviewer` 和带时区的 `reviewed_at`，例如 `2026-11-16T10:30:00+08:00`。三项全空的行继续待审。回填表可附来源和更正建议供对照，导入仅使用实际填写的确认字段。

```text
python scripts/merge_ocr_reviews.py --detection-export PATH_TO_EXPORT --current-ocr-review data/review/ocr_next/ocr_review.csv --batch-csv PATH_TO_COMPLETED_BATCH --output data/review/ocr_next/ocr_review_confirmed.csv
```

新表写到同一裁剪目录旁。命令对照生成裁剪时的导出、有效标注结果与裁剪实际字节，拒绝过期记录、重复区域或与既有确认冲突的原文。原表可继续留存。后续刷新使用最新的确认表，只有裁剪像素相同才沿用该条转录及审核人记录。
