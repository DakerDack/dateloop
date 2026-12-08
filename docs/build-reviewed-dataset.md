# 导出已审核的 YOLO 和 PaddleOCR 数据

先完成日期框、OCR 和分组复核，并按已确认的分组生成划分。使用同一份 Label Studio 导出、对应的检测复核 CSV 和从该批标注生成的 OCR 复核表。Python 环境需要 Pillow。

```text
python scripts/build_reviewed_dataset.py --dataset-alias dateloop-v0 --groups data/review/image_groups.csv --label-studio-dir data/label_studio --split-plan PATH_TO_CONFIRMED_SPLIT --detection-export PATH_TO_EXPORT --detection-review PATH_TO_DETECTION_REVIEW --ocr-review PATH_TO_OCR_REVIEW --output data/versions/dateloop-v0
```

先建好输出目录的父目录。脚本检查分组和样本覆盖、检测复核与标注内容、OCR 文字及裁剪像素。缺少审核、裁剪错配或同一组跨划分时，命令会报错并保留已有数据。后续版本用新输出目录，同时传入 `--previous-locked-list` 和 `--previous-locked-list-sha256`。SHA-256 必须来自上一次冻结时单独保存的记录或可信版本，避免从待检查的旧文件现场计算。脚本先核验旧名单的字节，再核对测试成员、图像和标注内容。

输出目录包含 YOLO 图片与标签、`yolo/data.yaml`、PaddleOCR 裁剪与 `ocr/train.txt`、`ocr/val.txt`、`ocr/test.txt`、本地追溯清单和锁定测试清单。YOLO 传入数据配置文件的绝对路径。PaddleOCR 以 `ocr/` 为图片根目录。锁定测试集只用于最终评价。

本地 `sample_id` 使用 `review_id`，交付状态为 `reviewed_local_pending_shared_validation`。以下发布准备步骤需要 B、C 确认对象前缀及平台 ID，并继续使用同一份正式审查通过的导出。

## 记录经人工决定排除的照片

若人工确认整张照片的日期无法可靠标注，保留原图、来源索引及 Label Studio 记录，在组内 CSV 填写 `review_id,reason,reviewer,reviewed_at`。时间使用带时区的 ISO 8601 格式。照片中仍有符合范围、可清晰标注的日期时，按 [日期复核说明](v0-date-label-review.md) 逐区域处理。待裁定照片继续留在复核队列。

使用同一份 CSV 给 `refresh_ocr_review.py`、`check_review_readiness.py`、`plan_group_splits.py` 及本构建命令添加 `--excluded-images PATH_TO_REVIEWED_EXCLUSIONS`。发布时生成公开预标注追溯也使用该选项。构建会核对排除记录与已规划版本一致，使用保留样本的平台 ID 表，并在本地划分计划和交付清单留存排除理由及复核人记录。

延续旧版本时继续使用已冻结的划分计划与其独立记录的哈希。若排除记录涉及已锁定测试成员，现有锁定检查会停止。在初始化划分时，即使某张 G2 照片被排除，已知同组的保留照片仍留在 train。

## 生成发布材料

如使用 Products-Real 的公开预标注，对每次新的 Label Studio 导出重新生成来源对照。脚本核验原 ZIP 哈希、内部标注文件和原始预测记录，保留链接到公开预标注的审核数据，允许后续人工修正实际框和文字。

```text
python scripts/prepare_source_preannotation_provenance.py --archive Products-Real.zip --archive-audit data/manifests/source_archive_audit.json --import-tasks data/label_studio/tasks.json --detection-export PATH_TO_EXPORT --output PATH_TO_NEW_SOURCE_PROVENANCE
```

准备平台 ID CSV，列名为 `review_id,sample_id,annotation_id,annotator_id,source`，覆盖全部入选样本。复用已分配的稳定样本 ID；标注 ID 由团队按标注版本分配。`annotator_id` 使用组内已确认的伪匿名来源标识，`source` 使用契约枚举，例如 `public_dataset`。准备发布配置 JSON，填写 `dataset_id`、`parent_dataset_id`（首版为 `null`）、UTC `created_at`、`split_policy_version`、`label_config_version`、`normalize_rule_version`、`created_by` 和组内 `s3_prefix`。对象前缀末尾使用该 `dataset_id`。按冻结的真实字典和配置完成 [OCR 字符检查](v0-date-label-review.md)。

在上面的构建命令增加以下选项。使用接受公开预标注来源的 [PR #12](https://github.com/DakerDack/dateloop/pull/12) 契约目录。Python 环境需要 `jsonschema`。纯手工标注可省略 `--source-provenance`。

```text
--publication-config PATH_TO_PUBLICATION_CONFIG --platform-ids PATH_TO_PLATFORM_CSV --contracts-dir PATH_TO_CONTRACTS/schemas --source-provenance PATH_TO_NEW_SOURCE_PROVENANCE
```

`publication/` 生成按平台 `sample_id` 排序的 canonical `manifest.json`、平台标注 JSON、`locked_test_list.json` 及哈希、`dataset_version_draft.json`。每条标注保留原像素坐标和 OCR 原文，原文使用正式 `normalize_rule_version` 标记，归一化结果由下游按该版本生成。草稿保留 `frozen=false`。有上一版本时，另传 `--previous-formal-locked-list`，并在配置写入独立保存的 `previous_locked_list_sha256`（`sha256:<hex>`）。工具核对上一版本 ID、锁定成员、分组、图片和标注内容。

## 对象验证与交接

将包中的 `yolo/`、`ocr/`、`publication/manifest.json` 和 `publication/annotations/` 上传到同一组内前缀，保留路径 `yolo/`、`ocr/`、`manifest.json` 和 `annotations/`。将锁定测试清单及校验值一并存档。构建生成的 `publication/upload_inventory.json` 列出这一批文件的路径及完整字节的 SHA-256，随交接材料交给 B、C。C 使用 [PR #6](https://github.com/DakerDack/dateloop/pull/6) 的校验工具在能访问实际对象的环境检查 manifest、锁定名单和对象存在性。

```text
python scripts/validate_manifest.py PATH_TO_OUTPUT/publication/manifest.json --locked-test-list PATH_TO_OUTPUT/publication/locked_test_list.json --locked-test-strict --check-objects
```

用同一组内 MinIO 连接设置运行下列命令，实际读取上传的 `manifest.json`、平台标注、YOLO 图片与标签，以及 OCR 裁剪与文本列表。命令使用 `minio` Python 包以及与 `validate_manifest.py` 相同的 `MINIO_*` 环境变量。报告记录已核验对象数和清单、manifest 的 SHA-256。对象不可读或字节哈希不符时返回非零。标注文件在这里对比完整文件字节，manifest 中的 `annotation_sha256` 仍按标注核心字段计算。

正式上传和读回使用显式配置的 `MINIO_ENDPOINT` 和 HTTPS。`upload_formal_minio_put_object.py` 默认提交清单内的全部对象。用 `--smoke-count N` 显式选择联调子集时，回执标明 smoke 范围。原始回执和对象清单保存在组内私密渠道，公开验收记录使用汇总计数。

使用确认记录生成冻结材料时，给 `build_formal_freeze_from_confirmation.py` 提供平台 `--dataset-id`，另用 `--dataset-alias` 保存便于阅读的版本名。交接清单使用平台 `sample_id` 时，通过 `--platform-ids` 传入上面的 CSV。脚本用 `review_id` 匹配分组表与划分计划，冻结清单保留平台 `sample_id`。CSV 必须与交接清单一一对应。使用同一审核 ID 的旧版局部交接清单可以省略此参数。交接清单中的已填分组必须与确认表一致。旧版缺少分组或仅含该条记录自己的 `unreviewed:<review_id>` 占位时，使用已确认的分组表。

```text
python scripts/verify_published_dataset.py PATH_TO_OUTPUT/publication/upload_inventory.json --report PATH_TO_NEW_READBACK_REPORT.json
```

B 在同一交付上验证 YOLO 和 PaddleOCR 的实际训练入口。保存 strict 校验、实际对象读取和训练入口验证记录后，由 C 按发布流程冻结。
