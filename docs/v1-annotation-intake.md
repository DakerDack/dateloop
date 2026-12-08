# V1 正式选样后的标注任务准备

B 已批准每臂 8 个独立来源组，每组一张，随机种子固定为 42。A 已复核 19 组离线真实候选的来源、许可和 V0 排重。A 负责初标和返包，C 负责独立复核，B 负责最终来源复核、冻结协议和正式选样。人员落实及 B 完成来源复核后再冻结。 [分工](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7090477079) · [C 的复核确认](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7093766641)

收到 B 正式生成的互斥名单后，从组内私密目录运行：

```text
python scripts/prepare_v1_annotation_intake.py --selection PATH_TO_SELECTION --source-metadata PATH_TO_FEATURE_METADATA --protocol PATH_TO_FROZEN_PROTOCOL --dataset-dir PATH_TO_REVIEWED_CANDIDATES --freeze-record PATH_TO_SIGNED_POOL_FREEZE --source-audit PATH_TO_A_SOURCE_AUDIT --storage-prefix v1_annotation_intake --output PATH_TO_NEW_OUTPUT
```

`PATH_TO_REVIEWED_CANDIDATES` 是私密解包目录，包含 `pool.jsonl`、`blocked_groups.json`、`feedback_scores.json` 和候选图片。A 的签收记录应包含最终复核日期、`A_labeler`、`A_independent_reviewer`、`approved_budget`、`eligible_groups`、`formal_pool_frozen=true`、`reviewed_inputs`、`v0_manifest_sha256` 及 `source_and_v0_exclusion_audit_sha256`。正式特征元数据与 A 确认的候选输入、B 的选样输出及协议通过哈希关联。脚本拒绝试跑来源、重复样本或组、改动过的图片和未签收的候选池。

将输出目录放入 A 本机 Label Studio 的文件服务根目录，目录相对位置须与 `--storage-prefix` 一致。导入 `tasks.json`，按混排匿名编号从空白开始。A 的协调人封存 `assignments_private.csv`、选样名单和分臂目录，复核定稿后用匿名编号把结果按臂对接。标注员和 C 的复核人使用相同的日期框、原文及计时规则。 [V0 日期框与原文规范](v0-date-label-review.md)

## 复核与两臂交付

保留 Label Studio 提交的旋转框。YOLO 标签取旋转框四个角点的最小水平外接矩形。OCR 沿原旋转框重采样并转正。水平框保留原有裁剪和边距。`ocr_review.csv` 的 `crop_bounds` 对水平框仍记录像素边界数组，对旋转框记录原框坐标、角度、输出尺寸和重采样方式。复核时按原框和对应的转正裁剪检查日期范围与原文。

标注员完成画框后，从 Label Studio 导出完整 JSON，保留原始首次有效提交记录和经复核修正后的导出。用冻结标注员的 Label Studio 数字账号 ID 生成复核工作表和 OCR 裁剪。若画框发生改变，重新生成复核目录，只在核对新框及裁剪后重新签收。

```text
python scripts/package_v1_reviewed_annotations.py prepare-review --intake PATH_TO_INTAKE --freeze-record PATH_TO_SIGNED_POOL_FREEZE --label-studio-export PATH_TO_EXPORT --labeler-id LS_ACCOUNT_ID --output PATH_TO_NEW_REVIEW
```

标注员对 `ocr_crops/` 逐框录入原文。A 私下交 C 匿名任务及原图、Label Studio 导出、OCR 裁剪和三份工作表，并附 `intake_receipt.json` 和冻结记录的 SHA-256。C 按匿名编号查看每处日期框和原文，验收后在 `box_review.csv` 和 `ocr_review.csv` 填写 `accepted`、冻结记录中的复核人名称和带时区的复核时间。

A 可用以下命令打包上述材料。`reviewer_handoff.zip` 带全部匿名图、首版和当前的日期框及追溯 ID、三份工作表和逐文件校验回执。C 的私密复核版保留日期框、时间字段和用于核验的 Label Studio 数字账号 ID。首次提交完成后、返工前立即保存原生导出，保留可核查的任务历史或时间证据，和两份导出一并私密交 C。首次复核前若尚未返工，两个导出参数可指向同一份文件，由首次提交的历史或时间证据支持这一选择。

```text
python scripts/package_v1_reviewed_annotations.py review-handoff --intake PATH_TO_INTAKE --freeze-record PATH_TO_SIGNED_POOL_FREEZE --first-label-studio-export PATH_TO_FIRST_EXPORT --label-studio-export PATH_TO_CURRENT_EXPORT --labeler-id LS_ACCOUNT_ID --review-dir PATH_TO_NEW_REVIEW --output PATH_TO_REVIEWER_HANDOFF
```

误框包含前缀、批次或时刻时，A 按复核意见修正。确认属于标注范围以外的区域从最终 Label Studio 框结果移除。确属日期但看不清或仍有争议的区域登记在返工清单，待 A、C 裁决后再验收。整张图仍无可验收区域时，由 A 和 B 对账并保留原分配及工时。

画框变更后，A 先保存旧导出，再导出修订结果并运行 `prepare-review` 生成新目录。A 补齐受影响裁剪的原文，C 用新目录复核受影响图片。确切的框、裁剪和身份绑定均相同的记录可从上次复核迁移。`effort.csv` 的 `qa_sec` 逐图累计多轮有效审核秒数，在 `timing_note` 分轮记录计时依据，A 的修改时间计入 `rework_sec`。确实没有对应活动可填零，缺失计时留空并说明原因。

```text
python scripts/package_v1_reviewed_annotations.py package --intake PATH_TO_INTAKE --freeze-record PATH_TO_SIGNED_POOL_FREEZE --label-studio-export PATH_TO_EXPORT --labeler-id LS_ACCOUNT_ID --review-dir PATH_TO_NEW_REVIEW --source-audit PATH_TO_A_SOURCE_AUDIT --output PATH_TO_NEW_HANDOFF
```

输出 `active/` 和 `random/` 两份新增训练数据，每臂包含 YOLO 图像及类别 `0` 标签、PaddleOCR 裁剪及 `ocr/train.txt`、样本映射与工时汇总。经授权私下交给 B 时附 `handoff_receipt.json`。B 将每臂分别加入同一冻结 V0 训练集，继续使用原验证集和锁定测试集。若有图无法验收，按原分配记录缺口并通知 B，再按已冻结的规则处理。
