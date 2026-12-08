# 数据冻结前的复核检查

在仓库根目录运行 `python scripts/check_review_readiness.py`。脚本默认从 `data/review/` 读取 `image_groups.csv`、`ocr_review.csv`、`label_studio_reviewed.json` 和 `detection_review.csv`。可以通过 `--review-dir` 或 `--detection-export` 指定本地文件。Label Studio JSON 需保留任务的 `data.review_id`、`data.source_image` 和标注列表。每张图片需对应一条有效检测标注。

1. 导出当前 Label Studio 任务 JSON，以该导出为本轮逐图核对的快照。
2. 运行 `python scripts/check_review_readiness.py --detection-export PATH_TO_EXPORT --prepare-detection-review`。生成的 `detection_review.csv` 中所有图片均为 `unreviewed`。已有 CSV 会保留。
3. 对照原图检查日期框是否完整、是否漏标。逐图确认后，将对应记录的 `review_status` 改为 `accepted`。如修正了框，重新导出，并使用 `--detection-review-log` 指定新文件生成队列。旧审核只可沿用到 `review_id`、`annotation_id`、`result_sha256` 均一致的记录。变更的标注需要重新确认，并核对其 OCR 裁剪和转录。
4. 运行 `python scripts/check_review_readiness.py --detection-export PATH_TO_EXPORT`。如果使用了新 CSV，加上 `--detection-review-log PATH_TO_LOG`。退出码 0 表示复核记录覆盖通过。非零时检查 JSON 中的 `issues_by_type` 和 `examples`。

人工完成逐图核对后填写 `reviewer` 和带时区的 ISO 8601 `reviewed_at`。旧表可补这两列，未复核行留空。复核记录与该次导出一并保存在组内。

本工具核验复核记录覆盖及其与 Label Studio 标注 ID、`result` SHA-256 的对应关系。目视审核由记录的负责人完成。正式冻结还需运行检测框类型、类别和几何校验，并用 [OCR 裁剪流程](refresh-ocr-review.md) 核对裁剪血缘，再核对分组隔离、锁定集和对象可读性。

## 分批目视复核

将本次要复核的 `review_id` 逐行写入文本文件，用当前完整 Label Studio 导出生成组内 HTML。文件引用本地原图，建立后在原位置打开。可用 `--notes` 传入由样本编号对应到提示文字的 JSON。使用工作区现有标签服务端口时可省略 `--port`。

```text
python scripts/review_detection_batch.py prepare --image-index data/label_studio/image_index.csv --export PATH_TO_EXPORT --review-ids PATH_TO_IDS --output PATH_TO_NEW_HTML
```

复核人在页面填入组内标识，检查整张原图中的日期是否漏标和每处框是否完整，再逐图点击确认。发现需要改框时，在 Label Studio 保存修订后重新导出，使用新快照生成该图的复核页。下载 CSV 后按下列命令生成新的全量复核表。合并会校验确认人、时间、标注 ID 和结果哈希，遇到过期记录则停止。

```text
python scripts/review_detection_batch.py merge --image-index data/label_studio/image_index.csv --export PATH_TO_CURRENT_EXPORT --review-log data/review/detection_review.csv --batch-csv PATH_TO_DOWNLOADED_CSV --output PATH_TO_NEW_FULL_CSV
```

将新全量表传给审核检查或交付构建脚本。HTML、批次 CSV 和原图留在组内，检测复核确认后仍需单独验证 OCR 原文与分组。
