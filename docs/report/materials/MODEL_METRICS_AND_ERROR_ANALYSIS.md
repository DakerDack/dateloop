# 模型指标与错误归因素材

所有模型横向比较均为真实 VAL 结果；**没有任何一项是 locked_test 指标**。

## 1. 统一评测协议

- 固定评估集：V0 Gate1 frozen VAL，177 张图、191 个 GT 日期区域。
- IoU 匹配阈值：0.50。
- detector confidence：0.25。
- 输入尺寸：640。
- predicted crop padding：0。
- pipeline：b-raw-date-pipeline-v0.1。
- YOLO 运行设备：CPU。Cloud Studio 当时为 Tesla V100 CC 7.0，而所用 PyTorch CUDA build 不包含该架构的 kernel；统一使用 CPU 保持四代检测评估一致。
- OCR：PaddleOCR GPU；Paddle 3.2.0 GPU kernel smoke PASS。
- V0/V2/V3 manifest 的 VAL 成员元数据全量等价：177/177 sample_id、image SHA、annotation SHA 与 URI 一致；missing/extra/mismatch 均为 0。

## 2. 四代端到端结果

| 版本 | matched GT | raw exact | E2E raw exact / 191 | 严格整图全对 / 177 |
|---|---:|---:|---:|---:|
| V0 | 186 | 164 | 85.86% | 140（79.10%） |
| V1 Active | 188 | **169** | **88.48%** | **143（80.79%）** |
| V2 | 188 | 167 | 87.43% | 133（75.14%） |
| V3 | 187 | 166 | 86.91% | 135（76.27%） |

V1 Active 是本次四代共同 VAL 上 E2E raw exact 和严格整图正确两项指标的最佳候选。V2/V3 新增数据后，端到端指标并未单调提升。V1 Active 因而冻结为唯一最终候选。

注意：raw exact / 191 是端到端日期区域原文精确匹配数除以 GT 区域总数；不能与 OCR 在 GT crop 上单独评估的 exact accuracy 混用。

## 3. YOLO 与 OCR 组件指标

| 版本/实验臂 | YOLO Precision | YOLO Recall | mAP50 | mAP50-95 | OCR GT-crop exact | OCR CER |
|---|---:|---:|---:|---:|---:|---:|
| V0 | 未在当前汇总中提供 | 未提供 | 0.9854998112 | 未提供 | 未提供 | 未提供 |
| V1 Active | 未在当前汇总中提供 | 未提供 | 0.9877235905 | 0.86117 | 183/191（95.81%） | 0.004343（约） |
| V1 Random | 未提供 | 未提供 | 0.9867750710 | 未提供 | 184/191（96.34%） | 0.0054289（约） |
| V2 | 0.9296905968 | 0.9476439791 | 0.9843513176 | 0.8457352338 | 183/191（95.81%） | 0.00542888165 |
| V3 | 0.9519978398 | 0.9685863874 | 0.9859276901 | 0.8439652597 | 186/191（97.38%） | 0.002714440825 |

V2→V3 的独立 OCR VAL：exact accuracy 从 183/191 升至 186/191，CER 从 0.00542888 降至 0.00271444，字符错误从 10 降至 5（参考字符 1,842）。这说明 V3 的 GT-crop OCR 指标改善，但不等同端到端指标改善，也不能据此断言新增样本有因果收益。

V2→V3 YOLO：precision/recall/mAP50 上升，mAP50-95 从 0.845735 降至 0.843965。报告应保留这一混合结果。

## 4. 聚合错误类别

错误类别定义：
- missed GT = 191 - matched GT。
- matched text error = matched GT - raw exact。
- extra prediction = predicted regions - matched GT；只有历史报告提供 predicted_regions 的实验臂才填写。
- 这些是聚合计数，不是逐样本恢复/退化清单。

| 版本/实验臂 | missed GT | matched text error | extra prediction | predicted regions |
|---|---:|---:|---:|---:|
| V0 | 5 | 22 | 17 | 203 |
| V1 Active | 3 | 19 | 17 | 205 |
| V1 Random | 5 | 27 | 15 | 201 |
| V2 | 3 | 21 | 未在当前汇总中提供 | 未提供 |
| V3 | 4 | 21 | 未在当前汇总中提供 | 未提供 |

V0→V1 Active：missed GT 减少 2，matched text error 减少 3，extra prediction 保持 17，严格整图正确增加 3。V1 Active 的改进不能归因于单一错误类别，也不能证明在线反馈驱动。

## 5. V1 Active / Random 逐图配对探索性对照

同一 177 张 VAL 图逐图配对：
- V0 → V1 Active：修复 13 张、退化 10 张，净增 3 张。
- V0 → V1 Random：修复 11 张、退化 14 张，净减 3 张。
- V1 Random → V1 Active：修复 12 张、退化 6 张，净增 6 张。
- McNemar 双侧检验：Active vs V0，p=0.677639；Active vs Random，p=0.237885。均未达到常用显著性阈值。

正确结论是：本次固定 VAL 上 Active 的观察指标高于 Random，但样本量有限、配对检验不显著，不能声称统计显著，也不能声称真实反馈选样更优。V1 Active/Random 使用 uncertainty + diversity，feedback_score=0。

## 6. 原始 E2E 汇总报告哈希

以下是四代真实 E2E VAL 原始报告的 SHA-256；报告文件保存在 Cloud Studio 私有实验目录，未将逐样本内容上传仓库。

| 版本 | 原始 E2E report SHA-256 |
|---|---|
| V0 | 81f05d96b2ed73b73d0228296cd9cbc423bdf78779497d96095dad41dbf3c6be |
| V1 Active | 63786c5fa797e363283714ec72b7427e1cedee1076320fe8fb3d1eb0f7c42e52 |
| V2 | 2062e3f0a900b7c416cd4690eb3b337d69923c999e079a111c86b0b3e6d85190 |
| V3 | 9c34636ae7d31a3327c3a8db03afa19724d957db8a34283e01550d3cd3b7be68 |

另有 four_generation_summary.json / CSV 与 version_artifact_sha256.txt；聚合结果校验 PASS。代码生成器已放在 [PR #35](https://github.com/DakerDack/dateloop/pull/35) 的 scripts/model_evolution/summarize_four_gen_val.py，需提供真实私有报告路径才能重新生成归因汇总。

## 7. 冷启动 R05 匹配更新预算 YOLO pilot

R05 使用 V0 冻结 train-only 训练视图，seed=42、imgsz=640、batch=5、accumulate=1；10 图与 50 图组使用相同初始权重和共同 VAL（177 图/191 区域）。两组各完成 210 次实际优化器更新、1,050 个名义训练图像实例。

| 训练组 | Precision | Recall | mAP50 | mAP50-95 |
|---|---:|---:|---:|---:|
| 10 图 | 0.695188 | 0.439791 | 0.521220 | 0.281493 |
| 50 图 | 0.720405 | 0.539605 | 0.634153 | 0.404922 |
| 50 图相对 10 图 | +2.52 pp | +9.98 pp | +11.29 pp | +12.34 pp |

此处仅是 YOLO 检测器的单种子 VAL pilot；不包含 OCR、E2E 或正式 locked_test。匹配 optimizer updates 和名义图像实例不代表严格等 FLOPs。A 已独立复核 81 项归档、数据成员摘要、配置/权重摘要、实际更新计数和 canonical VAL 指标。详细协议与哈希见 [R05 固定结果记录](https://github.com/DakerDack/dateloop/blob/f7b9962eb77b57f5f24b7ac048653918a45bd733/docs/evidence/coldstart_r05_matched_steps_results_20261226.md) 与 [PR #39](https://github.com/DakerDack/dateloop/pull/39)。

## 8. 来源

- [B 四代 E2E VAL 完成回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8035372417)
- [B 四代汇总工件及 SHA 校验](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8035431031)
- [B V2 训练回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8032302722)
- [B V3 训练回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8033664249)
- [B V2/V3 OCR 独立 VAL](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8033730232)
- [B V1 Active/Random 逐图配对回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8030094278)
- [C 独立重放与轻量化对照](../../evidence/IT-64/README.md)

机器可读表格见 model_metrics.csv 与 error_breakdown.csv。