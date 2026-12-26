# 图表、截图与现有证据文件索引

本文件只列出仓库中已有、可供报告成员选用的素材；不代表所有截图都适合放入正文。

## 1. Mermaid 图源

| 建议图号 | 文件 | 内容 |
|---|---|---|
| 架构图 | docs/report/figures/closed_loop.mmd | Gradio/FastAPI、推理、快照、反馈、worker、Label Studio、数据版本、训练、准入、部署 |
| 时序图 | docs/report/figures/feedback_flow.mmd | 预测快照、反馈落库、异步回流、标注、模型注册 |
| 状态图 | docs/report/figures/switch_rollback.mmd | 准入、active 切换、回滚与审计 |
| 详细架构 | docs/architecture/closed_loop.md | 信任边界、组件职责、数据契约、数据流和取舍 |

建议由报告成员从 Mermaid 源码导出高清 PNG/SVG，再插入答题纸；不要截图代码编辑器代替架构图。

## 2. 可用真实 UI 截图

IT-63 的三张截图来自本机 native V0/V1/V0 演示，商品图区域已模糊：
- docs/evidence/IT-63/final-demo-v0.png
- docs/evidence/IT-63/final-demo-v1.png
- docs/evidence/IT-63/final-demo-v0-after.png

说明：可用于展示真实模型切换前、V1 active、回滚后 V0；截图日期 2026-12-08。最新连续复合演示 IT-65 有结构化 JSON 回执，但没有在该目录提供新的 UI 截图。

## 3. 其他可用图示材料

- A 组已复核的三页答辩 PDF： [DateLoop_A_defense_20261224_reviewed.pdf](https://github.com/DakerDack/dateloop/releases/download/data-a-train-v2-v3-20261224/DateLoop_A_defense_20261224_reviewed.pdf)。该 PDF 是辅助答辩材料快照，不是最终课程报告；如引用其图表，应以本素材包中的最新四代 VAL 数据与 IT-65 状态为准。

## 4. 其他截图的使用边界

- IT-17：早期 UI/反馈/统计页面，部分属于 Mock 阶段。若使用，图注必须注明早期交互/Mock 展示，不可称为 native 真实模型识别。
- IT-28：部署页历史截图，不应覆盖 IT-65 的最终状态。
- IT-29：真实 native 识别页截图，可配合 README/回执说明其具体时点。
- IT-63：最清楚的 V0/V1/V0 切换截图。
- IT-65：最新完整复合演示回执（correct feedback、wrong feedback、LS task 21、switch/rollback、fail-closed、cold restart），文件 docs/evidence/IT-65/composite_demo_receipt.json。

## 5.1 R05 冷启动 matched-step 对照

R05 的指标来源为 [固定结果记录](https://github.com/DakerDack/dateloop/blob/f7b9962eb77b57f5f24b7ac048653918a45bd733/docs/evidence/coldstart_r05_matched_steps_results_20261226.md)，不是现有四代 E2E CSV。建议单独制作一张 10 图/50 图 YOLO 检测 VAL 对照图，展示 Precision、Recall、mAP50、mAP50-95 四项；图注必须标明 seed=42、每组 210 optimizer updates、共同 VAL 177 图/191 区域、单种子 pilot、非 OCR/E2E、非 locked_test、非严格等 FLOPs。不要把该图与 V0–V3 E2E 指标放在同一纵轴或混作同一任务指标。

## 5. 建议图表（从 CSV 生成）

| 建议图 | 数据来源 | 图表形式 | 注意 |
|---|---|---|---|
| 四代 E2E 对比 | model_metrics.csv | 两组柱状：raw exact /191、strict image /177 | 明确 VAL；V1 Active 最佳 |
| YOLO 指标 | model_metrics.csv | mAP50 与 mAP50-95 分组柱状 | 缺失值留空，不补估算 |
| OCR exact/CER | model_metrics.csv | exact accuracy 与 CER 分开呈现 | 不与 E2E 混用 |
| 错误类型分布 | error_breakdown.csv | missed GT、matched text error、extra prediction | V2/V3 extra prediction 当前缺失，图中留空 |
| 数据版本增量 | dataset_versions.csv | 训练图数与区域数折线/阶梯图 | 标明 V2/V3 来源为 Random 历史组 |
| ONNX trade-off | LIGHTWEIGHT_REPLAY_AND_ENVIRONMENT.md | detector 延迟、全链路延迟、体积对照 | 不可只画 detector latency；同时显示负结果 |

## 6. 证据目录（完整原始文件在仓库）

- docs/evidence/IT-03 至 IT-13：基础部署、API、反馈与标注 smoke。
- docs/evidence/IT-24、IT-26、IT-27、IT-28：数据 Gate、准入与部署相关验收。
- docs/evidence/IT-29、IT-30、IT-36：native 识别、E2E 与 fail-closed。
- docs/evidence/IT-44 至 IT-50：V1 目录隔离、缓存、数据/模型门禁。
- docs/evidence/IT-63：UI 截图及 V0/V1/V0 切换。
- docs/evidence/IT-64：ONNX、重放和连续演示原始回执。
- docs/evidence/IT-65：最新复合演示原始回执。

原始逐样本 VAL JSON 可能含 sample_id、OCR 文本和逐图预测，报告素材包不复制这些字段。正文只用聚合统计。