# B V1 offline pilot8 — 真实 V0 YOLO GPU 特征提取证据

> 日期 2026-11-22；证据等级：B 用户 Cloud Studio 实际终端输出；用途：**smoke-only / 候选池可读取与模型特征链路验证**。不是 V1 正式选样、标注、训练或反馈收益验证。除聚合数字外不包含逐样本 ID、私密图片或特征。

## 运行范围

- A 首批 8 张公开许可真实包装图片、8 个独立组；B 私密 ZIP+receipt 验证输出 `B V1 HANDOFF PREFLIGHT: PASS`（聊天回执仅确认收到该标志，参照此前内外 SHA 检查证据）。
- 在 B Cloud Studio 原有 `/workspace/dateloop/.venv-yolo` GPU 环境，使用已正式训练的 V0 YOLOv8n 权重运行 `scripts/model_evolution/extract_pool_features.py --smoke`，未执行训练、日期语义解析或标注。
- 脚本对每张图片提取 `embedding`，以 V0 YOLO 检测置信度计算 `top_box_confidence_margin` 不确定性信号。固定代码默认 `confidence-threshold=0.01`，该预测框数量**不等于日期 GT 数量，也不等于真正预测正确数**。
- 执行结果：`YOLO POOL FEATURE EXTRACTION: PASS`，`ELIGIBLE SAMPLES: 8`，`FEATURE DIMENSION: 256`，`NO DETECTION: 0`。
- 8 张图片的预测框数（去标识、按原日志序列汇总）分别为 **5、3、13、1、3、1、1、1**，合计 **28 个预测框**；每张至少有一个。
- 8 个不确定性观测（四位小数）为 **0.3633、0.6825、0.8440、0.0222、0.0805、0.0549、0.7208、0.3012**；范围 **0.0222–0.8440**。这些分数是选样启发式，不是检测/识别正确率，不得推断 V1 改善。
- 本次使用 `--smoke` 且未显式传 `--feedback`，因此脚本以**隐式全零评分**处理。对应 source metadata 应为 `status=smoke_completed`、`smoke_only=true`、`feedback_source=synthetic_zero`，记录的是技术 smoke 中未传分数文件，不表示外部真实反馈。A 原始 `feedback_scores.json` 均为 0 且 `review.json` 标记 `feedback_source=offline`；**图片来源是离线许可图片**，这与试跑评分的 provenance 分开表述。
- 源代码补充了显式 `--feedback-source offline --feedback <A原始全零评分文件>` 的将来使用路径；只有存在分数文件且全部评分为 0 才允许标记 `feedback_source=offline`。本次已经完成的 smoke**无需重跑或覆盖**，待正式协议冻结后生成新的输出即可。

## 门禁与后续

1. 19 张完整候选目前只处于 `shortlist_review_only`，`formal_pool_frozen=false`、`formal_budget_approved=false`；不能将 smoke 的 `candidates.jsonl` 或 source metadata 用于正式 `select_v1.py`。正式双臂仍需 B 用户确认预算、A/B 双方冻结完整来源/去重/组排除/标注与公平对照协议。
2. 当实际独立来源组至少 `2 * budget` 时，B 的已修复选样器执行主动组选取与剩余组的条件随机对照，强制 group disjoint；当前建议每臂 8 组只是课程规模草案，并非已经获批。
3. 任何后续训练须同初始化/相同超参数、固定独立评测口径，真实标注和工时验证；不能把 offline zero-score 对照写成“真实反馈驱动模型迭代”，也不得用 `locked_test` 迭代调参。
4. Cloud Studio 私有输出 `/workspace/private_dateloop/evaluations/v1-offline-pilot8-features-r01/` 中的 `candidates.jsonl` 包含潜在私有逐图 ID/向量，不上传 GitHub；`source_metadata.json` 原文件继续留在 B 私有目录，不覆盖。
