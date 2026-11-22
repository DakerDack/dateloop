# IT-30 真实模型一键 E2E

- 日期：2026-11-22
- API：本机 conda native API `127.0.0.1:8090`（`INFERENCE_BACKEND=native`）
- 依赖：Docker PostgreSQL / MinIO / worker / Label Studio；active policy `admission-v1`
- 脚本：`scripts/e2e_smoke.py --api-url http://127.0.0.1:8090`

## 结果

| 步骤 | 结果 |
| --- | --- |
| readiness | 200；postgres 持久化 |
| predict | 201；真实模型 `simulated=false`；随机合成图无日期，`normalized_date=null` |
| 快照读回 | 哈希与 parsed_output 一致 |
| 正确反馈 | `confirmed`，`priority=0`，不创建 LS 任务 |
| 有误反馈 | `pending` → worker `converted`，LS task 17 |
| stats | confirmed +1、converted +1，pending=0 |
| admission policy | `admission-v1` active，阈值正确 |
| draft 切换拒绝 | 自动跳过（policy 已 active） |
| 总结果 | **PASS** |

原始输出见 `e2e_smoke.txt` / `e2e_smoke.json`。

## 完整 UI 演示（7861，真实商品图）

- 先用 API warmup：`POST /predict` 201，0.58 s。
- Gradio 7861 上传正式 val 商品图 → 识别：页面耗时 1.36 s，`simulated=false`，真实模型 ID 与日期/OCR 正常显示。
- 完成正确反馈（`confirmed`）、有误反馈（`pending`）、刷新统计、部署页（active model + active policy）全流程。
- 该次演示的截图包含真实商品图，保存在仓库外本地目录，**不提交仓库**；仓库内仅保留已脱敏的 IT-29 识别截图。
- 该 UI 演示使用 native API（8090），不是 Docker 默认 Mock API。

## 说明

- 随机生成的测试图不是真实商品图，`normalized_date=null` 不代表模型在真实数据上的表现。
- 该 E2E 使用真实 V0 模型，不是 Mock；`simulated=false` 已逐条确认。
- 不包含权重、原图、凭据或完整哈希。
