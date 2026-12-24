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

## 当前状态摘要（2026-12-24）

**已实现并有本机证据：**
- 闭环架构、数据流、契约 v0.3、反馈去重/幂等、独立 worker、PG 持久化、Alembic、签名媒体、准入/切换/回滚；
- 真实 YOLO/PP-OCR native 推理（`simulated=false`）、per-model 受控目录与 SHA 绑定、V0/V1 真实切换/回滚（最终 active V0）；
- 正确/有误反馈持久化、API/UI→worker→Label Studio 回流与人工 review/correct；
- V0/V1 数据冻结、V1 条件式本地注册；报告/runbook 已更新到最终数字。

**仍未完成/限制（不得写成已完成）：**
- Docker API 默认仍为 Mock；Gradio 生产级认证未做；
- 默认 `configs/admission_policy.json` 仍为 `draft`，仅本机教学演示使用独立 demo-active 副本；
- ONNX detector 轻量化实验未获得压缩/整体提速收益（`docs/evidence/IT-64/`）；
- 外部生产部署未授权；locked_test 未读取；课程报告终稿由 B 统一整合。

## 与 A/B 章节的接口

- A：数据审计、manifest/split、locked_test、Label Studio 标签与来源构成；
- B：组件级权重/前后处理、val/test 指标、进化账本、模型三元组；
- C：架构图/数据流/契约/反馈链路/部署回滚/在线服务/轻量化对比（待模型）。

## 证据索引

`docs/evidence/IT-03`–`IT-13`；PR #3（契约）、PR #4（系统实现）。
