# V1 正式选样后的标注任务准备

B 已批准两组各 8 个独立来源组，每组一张，随机种子固定为 42。A 已复核 19 组离线真实候选的来源、许可和 V0 排重。等待一位实际标注员和另一位独立复核人，并由 B 完成最终来源审核后，再冻结候选池和实验协议。 [预算批准](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7081876615) · [人员确认](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7088863590)

收到 B 正式生成的互斥名单后，从组内私密目录运行：

```text
python scripts/prepare_v1_annotation_intake.py --selection PATH_TO_SELECTION --source-metadata PATH_TO_FEATURE_METADATA --protocol PATH_TO_FROZEN_PROTOCOL --dataset-dir PATH_TO_REVIEWED_CANDIDATES --freeze-record PATH_TO_SIGNED_POOL_FREEZE --source-audit PATH_TO_A_SOURCE_AUDIT --storage-prefix v1_annotation_intake --output PATH_TO_NEW_OUTPUT
```

`PATH_TO_REVIEWED_CANDIDATES` 是私密解包目录，包含 `pool.jsonl`、`blocked_groups.json`、`feedback_scores.json` 和候选图片。A 的签收记录应包含最终复核日期、`A_labeler`、`A_independent_reviewer`、`approved_budget`、`eligible_groups`、`formal_pool_frozen=true`、`reviewed_inputs`、`v0_manifest_sha256` 及 `source_and_v0_exclusion_audit_sha256`。正式特征元数据与 A 确认的候选输入、B 的选样输出及协议通过哈希关联。脚本拒绝试跑来源、重复样本或组、改动过的图片和未签收的候选池。

将输出目录放入 A 本机 Label Studio 的文件服务根目录，目录相对位置须与 `--storage-prefix` 一致。只导入 `tasks.json`。任务图已经用匿名编号混排，任务不包含试验臂、评分、预测框或真值。`assignments_private.csv` 由协调人与审核人私下留存，按匿名编号连接真实工时与按臂导出的标注。使用 [V0 日期框与原文规范](v0-date-label-review.md)，在两臂保持相同标注配置、复核规则和计时方式。

## 复核与两臂交付

标注员完成画框后，从 Label Studio 导出完整 JSON，保留原始首次有效提交记录和经复核修正后的导出。用冻结标注员的 Label Studio 数字账号 ID 生成复核工作表和 OCR 裁剪。若画框发生改变，重新生成复核目录，只在核对新框及裁剪后重新签收。

```text
python scripts/package_v1_reviewed_annotations.py prepare-review --intake PATH_TO_INTAKE --freeze-record PATH_TO_SIGNED_POOL_FREEZE --label-studio-export PATH_TO_EXPORT --labeler-id LS_ACCOUNT_ID --output PATH_TO_NEW_REVIEW
```

标注员对 `ocr_crops/` 逐框录入原文。独立复核人查看同一匿名任务中的全部日期框和裁剪图，在 `box_review.csv` 和 `ocr_review.csv` 确认后填写 `accepted`、冻结记录中的复核人名称及带时区的复核时间。`effort.csv` 按图记录初次画框、OCR、复核和返工的实际秒数及计时来源。确实没有对应活动可记录零秒，计时缺失留空并写明原因。协调人保存原始操作记录。

```text
python scripts/package_v1_reviewed_annotations.py package --intake PATH_TO_INTAKE --freeze-record PATH_TO_SIGNED_POOL_FREEZE --label-studio-export PATH_TO_EXPORT --labeler-id LS_ACCOUNT_ID --review-dir PATH_TO_NEW_REVIEW --source-audit PATH_TO_A_SOURCE_AUDIT --output PATH_TO_NEW_HANDOFF
```

输出 `active/` 和 `random/` 两份新增训练数据，每臂包含 YOLO 图像及类别 `0` 标签、PaddleOCR 裁剪及 `ocr/train.txt`、样本映射与工时汇总。经授权私下交给 B 时附 `handoff_receipt.json`。B 将每臂分别加入同一冻结 V0 训练集，继续使用原验证集和锁定测试集。若有图无法验收，按原分配记录缺口并通知 B，再按已冻结的规则处理。
