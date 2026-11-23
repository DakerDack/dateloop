# V1 正式选样后的标注任务准备

B 已批准两组各 8 个独立来源组，每组一张，随机种子固定为 42。A 已复核 19 组离线真实候选的来源、许可和 V0 排重。等待一位实际标注员和另一位独立复核人，并由 B 完成最终来源审核后，再冻结候选池和实验协议。 [预算批准](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7081876615) · [人员确认](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7088863590)

收到 B 正式生成的互斥名单后，从组内私密目录运行：

```text
python scripts/prepare_v1_annotation_intake.py --selection PATH_TO_SELECTION --source-metadata PATH_TO_FEATURE_METADATA --protocol PATH_TO_FROZEN_PROTOCOL --dataset-dir PATH_TO_REVIEWED_CANDIDATES --freeze-record PATH_TO_SIGNED_POOL_FREEZE --source-audit PATH_TO_A_SOURCE_AUDIT --storage-prefix v1_annotation_intake --output PATH_TO_NEW_OUTPUT
```

`PATH_TO_REVIEWED_CANDIDATES` 是私密解包目录，包含 `pool.jsonl`、`blocked_groups.json`、`feedback_scores.json` 和候选图片。A 的签收记录应包含最终复核日期、`A_labeler`、`A_independent_reviewer`、`approved_budget`、`eligible_groups`、`formal_pool_frozen=true`、`reviewed_inputs`、`v0_manifest_sha256` 及 `source_and_v0_exclusion_audit_sha256`。正式特征元数据与 A 确认的候选输入、B 的选样输出及协议通过哈希关联。脚本拒绝试跑来源、重复样本或组、改动过的图片和未签收的候选池。

将输出目录放入 A 本机 Label Studio 的文件服务根目录，目录相对位置须与 `--storage-prefix` 一致。只导入 `tasks.json`。任务图已经用匿名编号混排，任务不包含试验臂、评分、预测框或真值。`assignments_private.csv` 由协调人与审核人私下留存，按匿名编号连接真实工时与按臂导出的标注。使用 [V0 日期框与原文规范](v0-date-label-review.md)，在两臂保持相同标注配置、复核规则和计时方式。
