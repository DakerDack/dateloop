# DateLoop 报告素材包（非报告正文）

整理日期：2026-12-26  
用途：供报告撰写成员直接取用已经核实的实验数据、系统证据、截图、图表数据和来源索引。**本目录不代替课程报告，不包含代写的章节正文。**

## 使用顺序

1. 先看 [数据版本与来源血缘](DATASET_AND_PROVENANCE.md)，确认每轮数据是什么、从哪里来、哪些数据没有进入训练。
2. 用 [模型指标与错误统计](MODEL_METRICS_AND_ERROR_ANALYSIS.md) 生成四代对比表、R05 冷启动检测对照和错误图。配套 CSV 在本目录。
3. 用 [系统验收与演示证据](SYSTEM_VALIDATION_AND_DEMO_EVIDENCE.md) 组织架构、反馈、切换/回滚和真实演示部分。
4. 用 [轻量化与重放记录](LIGHTWEIGHT_REPLAY_AND_ENVIRONMENT.md) 说明 ONNX 负结果、V1 重放及评测环境。
5. 用 [未完成项与表述边界](LIMITATIONS_AND_PENDING_ITEMS.md) 避免把未完成实验写成成果。
6. 用 [图表与截图索引](FIGURES_AND_SCREENSHOTS.md) 选取现有素材。
7. 用 [团队分工与 AI 协作来源](TEAM_ROLES_AND_AI_COLLABORATION.md) 整理分工与 AI 使用附录。

## 结构

| 文件 | 内容 |
|---|---|
| DATASET_AND_PROVENANCE.md | V0/V1/V2/V3、冷启动子集、locked_test 元数据、来源与血缘 |
| MODEL_METRICS_AND_ERROR_ANALYSIS.md | 四代统一 VAL、YOLO/OCR 组件指标、E2E、错误类型与配对分析 |
| SYSTEM_VALIDATION_AND_DEMO_EVIDENCE.md | 架构证据、162 项测试、IT-63/64/65 实机验收 |
| LIGHTWEIGHT_REPLAY_AND_ENVIRONMENT.md | ONNX 真实对照、V1 重放、硬件/软件环境 |
| LIMITATIONS_AND_PENDING_ITEMS.md | 当前缺口、未完成实验、严格表述边界 |
| FIGURES_AND_SCREENSHOTS.md | Mermaid 图、截图、证据文件和建议图表清单 |
| TEAM_ROLES_AND_AI_COLLABORATION.md | A/B/C 职责、AI 使用证据与待成员确认项 |
| REFERENCE_SOURCES.md | 8 篇论文/技术报告与 3 份官方文档候选 |
| COURSE_RUBRIC_AND_SUBMISSION_CHECKLIST.md | 五项评分权重、技术硬要求与最终提交核对表 |
| TRAINING_RUN_SUMMARY.md | 四代训练与 R05 冷启动 YOLO pilot、已确认参数、运行环境与私有工件边界 |
| model_metrics.csv | 可直接用于报告表格/绘图的逐版本聚合指标 |
| dataset_versions.csv | 数据版本与增量规模 |
| error_breakdown.csv | 错误类别计数，未公开逐样本数据 |
| system_acceptance.csv | 系统验收状态总表 |

## 关键来源

- [A 数据交接与审核（PR #31 分支）](https://github.com/DakerDack/dateloop/tree/feat/a-v2-v3-trainval-handoff/docs/evidence/sprint-20261224/A)
- [A V2 交接](https://github.com/DakerDack/dateloop/issues/27#issuecomment-8029061216) · [A V3/冷启动交接](https://github.com/DakerDack/dateloop/issues/27#issuecomment-8029129366)
- [B 训练与四代 VAL 记录](https://github.com/DakerDack/dateloop/issues/28)
- [C 轻量化、重放与连续演示](../../evidence/IT-64/README.md)
- [C 最终复合演示](../../evidence/IT-65/README.md)
- [A 封存测试元数据交接（PR #31 分支）](https://github.com/DakerDack/dateloop/blob/feat/a-v2-v3-trainval-handoff/docs/evidence/sprint-20261224/A/LOCKED_TEST_METADATA_HANDOFF_20261224.md)
- [B 单次 locked_test runner（仍为 Draft PR #32）](https://github.com/DakerDack/dateloop/pull/32)
- [B 报告素材/复现代码 PR #35](https://github.com/DakerDack/dateloop/pull/35)

## 数字使用规则

- V0/V1/V2/V3 模型横向对比全部是同一份冻结 VAL：177 张图、191 个 GT 日期区域；不是 locked_test。
- 端到端 raw exact、GT-crop OCR exact、YOLO mAP 是不同指标，不可互换。
- V1 Active 是本次四代统一 VAL 的最佳候选；V2/V3 并非单调提升。
- R05 冷启动 10/50 图是单种子 YOLO 检测 VAL pilot：每组 210 次更新、1,050 个名义图像实例；mAP50 0.521220→0.634153，mAP50-95 0.281493→0.404922；不是 OCR/E2E 或正式 test。
- V1 Active/Random 对照使用 uncertainty + diversity 代理信号，feedback_score=0；不能称为真实反馈驱动选样。
- V2/V3 新增图来自已审核的 V1 Random 对照样本组；真实在线反馈入训数为 0。
- IT-65 是系统复合演示 PASS，不是 locked_test 评估。
- PR #32 的 VAL 双环境 smoke 不等于正式 test。A 最终 approval 和正式 locked_test 运行仍未完成。
- C 的独立重放 170/191、144/177 与 B 的统一 E2E 169/191、143/177 来自不同匹配/比较实现；应分开标注。

## 数据安全

本素材包只保存脱敏聚合、版本 ID、哈希、代码路径和可公开的运行摘要。不复制或新增以下内容：原始商品图、逐样本预测/标注、locked_test 对象或标签、模型权重、访问令牌、approval 文件/秘密、私密数据路径。现有 IT-64/IT-65 证据中若有逐样本信息，引用 README/聚合字段即可，不要把逐样本 JSON 复制进报告或附录。

## 与报告草稿的关系

报告正文草稿由报告负责人维护。报告正文草稿由报告负责人维护；本素材目录提供数据表、验收事实和来源链接。R05 最新结果已同步到正文草稿和本目录，不应再沿用早期“10/50 尚无训练结果”的表述。