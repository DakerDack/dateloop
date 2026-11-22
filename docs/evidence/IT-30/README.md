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

## 说明

- 随机生成的测试图不是真实商品图，`normalized_date=null` 不代表模型在真实数据上的表现。
- 该 E2E 使用真实 V0 模型，不是 Mock；`simulated=false` 已逐条确认。
- 不包含权重、原图、凭据或完整哈希。
