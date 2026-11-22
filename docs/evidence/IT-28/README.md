# IT-28 C-side VAL、准入激活与真实模型切换/回滚

- 日期：2026-11-22
- 环境：本机 conda native runtime（CPU）+ 本地 Docker Compose（PostgreSQL/MinIO/API/worker）
- 结论：C-side 全量 val 复现 B 的指标；本地测试 policy 已激活；真实 ModelVersion 已注册并完成 switch/rollback
- **治理边界**：这些是 C 本地测试结果；B 只确认 draft 阈值，尚未正式批准 active/registered/生产部署。仓库默认 policy 保持 draft，本地 active 配置为 `configs/admission_policy.v0-local.json`。
- 重要边界：本机 native API 已接入真实推理；Docker API 默认仍为 Mock

## 1. C-side 全量 val（177 张）

| 指标 | C 侧结果 | B 报告 |
| --- | --- | --- |
| val 原图 | 177 | 177 |
| GT 日期区域 | 191 | 191 |
| YOLO 预测区域 | 203 | 203 |
| IoU≥0.5 匹配 | 186 | 186 |
| raw-text 完全匹配 | 164 | 164 |
| 整图完全正确 | 140 | 140 |
| 检测匹配召回 | 97.38% | 97.38% |
| E2E raw-text exact recall | 85.86% | 85.86% |
| 已匹配区域 raw-text 准确率 | 88.17% | 88.17% |
| 整图全对率 | 79.10% | 79.10% |
| CPU p50 / p95 | 347.44 ms / 664.03 ms | — |

C 侧独立复算与 B 的逐项计数、比率完全一致；locked_test 未参与。

## 2. 准入策略（B 已确认阈值）

本机验证使用 `configs/admission_policy.v0-local.json`（active，**LOCAL TEST ONLY**，待 B 正式批准）；仓库默认 `configs/admission_policy.json` 已回退为 draft。以下为本地测试阈值：

| 字段 | 值 |
| --- | --- |
| policy_version | `admission-v1` |
| min_sample_count | 177 |
| min_detection_map50 | 0.95 |
| min_ocr_exact_match | 0.93 |
| max_ocr_cer | 0.01 |
| max_p95_latency_ms | 800 |
| max_size_bytes | 209715200（200 MiB） |

真实指标：mAP50 0.9855、OCR exact 0.9581、CER 0.004343、p95 664.03 ms、模型 140,478,894 bytes。

## 3. 模型注册与切换/回滚

- candidate 双组件、配置、字典、环境锁、pipeline 已上传到本地 MinIO `dateloop-models`。
- `POST /api/v1/models`：201，`status=registered`，双组件权重 SHA 与 candidate manifest 一致。
- `POST /api/v1/deployments/switch`：200，真实 V0 成为 active，previous 指向原 Mock 部署。
- `POST /api/v1/deployments/rollback`：200，回到原部署。
- 再次 switch：200，真实 V0 恢复 active。
- `/deployments/audit`：switch → rollback → switch 三条 `success`。

## 4. 边界与下一步

- 本次切换验证的是**部署指针、准入与审计**，不是 API 请求已经走真实模型。
- `apps/api/app/api.py` 的 `/predict` 仍是内联 Mock；下一步需要把 NativeAdapter 接入 API 配置与请求路径，并在具备 YOLO/Paddle 运行时的环境中重跑 Gradio/端到端。
- 仓库不包含权重、原图、逐样本原文、URI 或完整哈希。
