# C 侧报告与图示材料

## 文件

| 文件 | 内容 |
| --- | --- |
| `C_sections_draft.md` | C 主笔章节草稿：系统设计、在线服务与反馈回流、讨论/局限、证据与 AI 清单 |
| `figures/closed_loop.mmd` | 闭环总体架构 |
| `figures/feedback_flow.mmd` | 快照→反馈→worker→LS 时序 |
| `figures/switch_rollback.mmd` | 准入/切换/回滚状态机 |
| `../demo/runbook.md` | 现场演示步骤、检查清单、失败兜底 |

## 渲染图

Mermaid 源文件可直接在 VS Code Mermaid 插件/Mermaid Live 中渲染；如本机有 Node：

```bash
npx @mermaid-js/mermaid-cli -i figures/closed_loop.mmd -o figures/closed_loop.png -w 1600
npx @mermaid-js/mermaid-cli -i figures/feedback_flow.mmd -o figures/feedback_flow.png -w 1600
npx @mermaid-js/mermaid-cli -i figures/switch_rollback.mmd -o figures/switch_rollback.png -w 1200
```

> 提交前确认图片清晰、字号可读；报告正文 ≤20 页，C 章节以图/表优先。

## 当前写作边界

**已实现（可写）：**
- 闭环架构、数据流、契约 v0.2、反馈去重/幂等、独立 worker、PG 持久化、Alembic、签名媒体、准入/切换/回滚（dummy 流程验证）、镜像固定/凭据隔离；
- Gradio 基础版（上传/框/OCR/反馈/统计/部署管理，`docs/evidence/IT-13`）。

**未完成（必须标注，不得写成已完成）：**
- “正确”反馈未持久化；Gradio 生产级认证未做；
- 真实 YOLO/PP-OCR 推理（当前 Mock `simulated=true`）；
- 模型轻量化/ONNX；
- 正式模型指标/延迟/体积（待 B）；
- A 的 manifest/split/label config（v1 未冻结）。

## 与 A/B 章节的接口

- A：数据审计、manifest/split、locked_test、Label Studio 标签与来源构成；
- B：组件级权重/前后处理、val/test 指标、进化账本、模型三元组；
- C：架构图/数据流/契约/反馈链路/部署回滚/在线服务/轻量化对比（待模型）。

## 证据索引

`docs/evidence/IT-03`–`IT-13`；PR #3（契约）、PR #4（系统实现）。
