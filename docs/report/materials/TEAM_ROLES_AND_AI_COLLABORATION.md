# 团队分工与 AI 协作证据索引

本文件整理已有记录，不替成员虚构工作量、工具使用次数或贡献比例。

## 1. 模块职责

| 成员 | 主要职责 | 可核验产物 |
|---|---|---|
| A | 数据与标注：来源/许可、标注复核、分组划分、manifest、V2/V3/冷启动视图、locked_test 元数据 | PR #31 分支 A README、DEFENSE_HANDOFF、LOCKED_TEST_METADATA_HANDOFF；Issue #27 |
| B | 模型与实验：YOLO/PaddleOCR 训练、四代 VAL、V1 Active/Random 对照、错误统计、训练来源/权重哈希、课程账本和源码复现工具 | Issue #28；PR #35；docs/report/materials/model_metrics.csv |
| C | 在线系统：FastAPI、Gradio、PostgreSQL、MinIO、worker、Label Studio 回流、模型注册/切换/回滚、ONNX/重放/连续演示 | docs/architecture/closed_loop.md；docs/evidence/IT-63/64/65；docs/report/C_sections_draft.md |

姓名、学号与贡献比例由三名成员本人确认，不从 GitHub 账号推断。

## 2. A 侧 AI 使用记录

A 侧交接说明记录：Codex 用于辅助脚本编写、文件哈希复核、训练视图组装、加载预检和交接记录整理。新增标注由 A 完成人工审核，C 独立复核；训练样本数量来自实际文件清单和预检输出。

来源：[A 组数据交接说明](https://github.com/DakerDack/dateloop/blob/feat/a-v2-v3-trainval-handoff/docs/evidence/sprint-20261224/A/README.md)（PR #31 分支）。

## 3. C 侧 AI 使用记录

C 的 IT-64 说明记录：Claude Code/Codex 辅助 ONNX 导出、CPU 基准、VAL 重放脚本和连续演示脚本。C 报告的数字来自本机真实运行输出，保留 JSON；没有使用 Mock 代替 native 推理，也没有将估算值写成实测。

来源：[IT-64 README](../../evidence/IT-64/README.md)。

## 4. B 侧 AI 使用记录（需 B 最终确认）

B 的可核验工作包括：训练/评估脚本与测试的开发和审查、四代 E2E 指标汇总、训练来源/manifest/权重哈希检查、V0–V3 账本工具、冷启动身份预检、源码安全打包工具及 GitHub 证据整理。相关实现和 CI 见 [PR #35](https://github.com/DakerDack/dateloop/pull/35)，实际训练/验证结果见 [Issue #28](https://github.com/DakerDack/dateloop/issues/28)。

报告附录应由 B 按实际使用情况补齐具体 AI 工具名称、任务范围、人工复核方法和结果。不要仅凭“AI 生成代码”描述整个实验，也不要把模型训练/指标本身归因于 AI；训练由真实训练环境执行，指标由实际评估脚本生成。

## 5. 交付给报告成员的最小核对清单

- [ ] A 确认数据来源、许可、增量、反馈入训=0 和冷启动状态。
- [ ] B 确认模型指标、评测协议、错误类别、AI 使用记录。
- [ ] C 确认 IT-65、Mock/native、默认 admission policy、ONNX 负结果。
- [ ] 三名成员本人确认姓名、学号、贡献比例。
- [ ] 所有 AI 使用条目都有人工核验说明；不虚构工具或实验结果。