# 课程评分要求与最终提交核对表

来源：DateLoop 三人协作与第 0 阶段开工执行文档 v0.1（2026-11-02），并与 DateLoop 答题卡缺失清单中的提交约束交叉核对。此文件是报告素材与自查清单，不替代教师发布的正式要求或指定答题纸。

## 1. 五项评分权重

| 评分模块 | 权重 | 对应素材 |
|---|---:|---|
| 闭环架构设计 | 20% | SYSTEM_VALIDATION_AND_DEMO_EVIDENCE.md；C 侧章节草稿；Mermaid 架构/时序/状态图 |
| 冷启动与智能预标注 | 15% | DATASET_AND_PROVENANCE.md；10/50 图准备证据；预标注与真人计时状态 |
| 数据资产 | 15% | DATASET_AND_PROVENANCE.md；A V2/V3 交接、manifest、来源许可与分组隔离 |
| 模型进化与归因 | 30% | MODEL_METRICS_AND_ERROR_ANALYSIS.md；model_metrics.csv；error_breakdown.csv；PR #35 账本/归因工具 |
| 在线服务与反馈 | 20% | SYSTEM_VALIDATION_AND_DEMO_EVIDENCE.md；IT-63/64/65；system_acceptance.csv |

## 2. 技术硬要求

- YOLO 与 PaddleOCR 均应有真实微调训练证据。
- 至少三轮进化账本，包含 V0 基线与 V1/V2/V3 轮次；每轮记录数据版本、配置、代码版本、权重 SHA、验证指标。
- 锁定测试集不得用于训练、调参、模型准入或候选选择；最终测试只能在冻结候选后按授权流程进行。
- 至少一个历史模型可用“数据集版本 + 训练配置 + 代码版本”三元组重放评估。
- 模型指标应覆盖 YOLO mAP、OCR exact/CER、端到端识别、延迟、体积，并按错误类别分析。
- 同预算对照应保持候选池、训练预算、初始化、训练配置和评估协议可比；统计不显著时如实报告。
- 反馈链路的“已回流标注”与“已进入数据集并参与训练”必须区分。

## 3. 报告与提交格式

- 中文报告正文不少于 2,000 字。
- 全文不超过 20 页。
- 使用课程指定的深圳大学考试答题纸/模板。
- 提交可编辑 DOCX 与 PDF（如教师要求）。
- 提交源代码与 AI 协作清单。
- 参考文献建议 8–12 条真实可核来源，正文有对应引用。
- 包含架构图、版本血缘图、反馈流程图、真实运行截图、各轮模型对比、错误归因和完成度/边界说明。
- 所有主要数字必须追溯到实际日志、评估报告、哈希或演示回执。
- 不包含 token、私钥、私密 URI、原始私有图像、模型权重或未授权测试集材料。

## 4. 报告成员提交前逐项核对

- [ ] 五项评分模块都有明确成果、证据和限制说明。
- [ ] YOLO 与 OCR 训练 run 均有 completed metadata 和权重 SHA。
- [ ] V0/V1/V2/V3 指标使用同一冻结 VAL，且标明分母与评估协议。
- [ ] 组件级 YOLO/OCR 指标与 E2E 指标分开。
- [ ] V1 Active/Random 的代理选样策略和不显著检验如实描述。
- [ ] V2/V3 的真实在线反馈入训数写为 0。
- [ ] R05 10/50 图结果仅写成单种子 YOLO 检测 VAL pilot；不写成 OCR/E2E、多种子或 locked_test 结果；真人计时不编造。
- [ ] ONNX 轻量化负结果完整呈现，不只摘 detector 单项加速。
- [ ] IT-65 本机复合演示与正式 locked_test 评估严格区分。
- [ ] Docker Mock、native API、默认 admission policy draft 和未授权生产部署边界明确。
- [ ] locked_test 未运行则不填写 test 指标。
- [ ] A/B/C 姓名、学号、贡献比例由成员本人确认。
- [ ] DOCX/PDF 页数、图表清晰度、表格分页、引用格式和数字一致性检查完成。

## 5. 当前项目状态的重点提醒

- 已完成：V0–V3 YOLO/OCR 训练；共同冻结 VAL 四代 E2E；IT-65 复合演示；V1 历史重放；ONNX 对照（负结果）。
- 部分完成：轻量化（ONNX 未取得压缩/整体提速收益）；冷启动 R05 已完成单种子 YOLO matched-step VAL pilot，但尚无 OCR/E2E、多种子结果；真人计时仍未完成。
- 未完成：真人预标注效率计时；真实在线反馈进入训练；正式 locked_test E2E；外部生产部署。
- V1 Active 是四代共同 VAL 上唯一最佳候选；正式 locked_test 仍未运行，PR #32 仍为 Draft 且 A 最终 approval/独立存储审计未完成。
