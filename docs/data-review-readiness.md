# 数据冻结前的复核检查

在仓库根目录运行 `python scripts/check_review_readiness.py`。脚本默认从 `data/review/` 读取 `image_groups.csv`、`ocr_review.csv`、`label_studio_reviewed.json` 和 `detection_review.csv`。可以通过 `--review-dir` 或 `--detection-export` 指定本地文件。Label Studio JSON 需保留任务的 `data.review_id`、`data.source_image` 和标注列表。每张图片需对应一条有效检测标注。

1. 导出当前 Label Studio 任务 JSON，以该导出为本轮逐图核对的快照。
2. 运行 `python scripts/check_review_readiness.py --detection-export PATH_TO_EXPORT --prepare-detection-review`。生成的 `detection_review.csv` 中所有图片均为 `unreviewed`。已有 CSV 会保留。
3. 对照原图检查日期框是否完整、是否漏标。逐图确认后，将对应记录的 `review_status` 改为 `accepted`。如修正了框，重新导出，并使用 `--detection-review-log` 指定新文件生成队列。旧审核只可沿用到 `review_id`、`annotation_id`、`result_sha256` 均一致的记录。变更的标注需要重新确认，并核对其 OCR 裁剪和转录。
4. 运行 `python scripts/check_review_readiness.py --detection-export PATH_TO_EXPORT`。如果使用了新 CSV，加上 `--detection-review-log PATH_TO_LOG`。退出码 0 表示复核记录覆盖通过。非零时检查 JSON 中的 `issues_by_type` 和 `examples`。

复核记录应与该次导出保存在组内数据目录中。检测框检查绑定 Label Studio 标注 ID 和 `result` 的 SHA-256，因此自动提交或导出 JSON 本身无法产生审核记录。正式冻结还需检查图片、框坐标和 OCR 裁剪血缘，验证分组跨划分隔离、locked_test 内容及共享对象可读性。
