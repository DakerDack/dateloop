# 导出已审核的 YOLO 和 PaddleOCR 数据

先完成日期框、OCR 和分组复核，并按已确认的分组生成划分。使用同一份 Label Studio 导出、对应的检测复核 CSV 和从该批标注生成的 OCR 复核表。Python 环境需要 Pillow。

```text
python scripts/build_reviewed_dataset.py --dataset-alias dateloop-v0 --groups data/review/image_groups.csv --label-studio-dir data/label_studio --split-plan PATH_TO_CONFIRMED_SPLIT --detection-export PATH_TO_EXPORT --detection-review PATH_TO_DETECTION_REVIEW --ocr-review PATH_TO_OCR_REVIEW --output data/versions/dateloop-v0
```

先建好输出目录的父目录。脚本检查分组和样本覆盖、检测复核与标注内容、OCR 文字及裁剪像素。缺少审核、裁剪错配或同一组跨划分时，命令会报错并保留已有数据。后续版本用新输出目录，同时传入 `--previous-locked-list` 和 `--previous-locked-list-sha256`。SHA-256 必须来自上一次冻结时单独保存的记录或可信版本，避免从待检查的旧文件现场计算。脚本先核验旧名单的字节，再核对测试成员、图像和标注内容。

输出目录包含 YOLO 图片与标签、`yolo/data.yaml`、PaddleOCR 裁剪与 `ocr/train.txt`、`ocr/val.txt`、`ocr/test.txt`、本地追溯清单和锁定测试清单。YOLO 传入数据配置文件的绝对路径。PaddleOCR 以 `ocr/` 为图片根目录。锁定测试集只用于最终评价。

本地 `sample_id` 使用 `review_id`，交付状态为 `reviewed_local_pending_shared_validation`。发布前需映射稳定的平台样本 ID 和正式 dataset_id，确认 B 可访问的对象 URI，用 PR #6 的 strict locked-test 校验核对正式清单和对象，并由 B 启动两个训练入口验证数据加载。
