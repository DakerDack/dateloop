# IT-07 按 B 评审修订 API 的证据

- 日期：2026-11-04
- 范围：组件级 ModelVersion、AdmissionReport/策略、Idempotency-Key、产物 SHA256、readiness 标注
- 环境：本机 Docker Compose，API mirror 重建，worker 启用

## 实测结果（`summary.json`）

| 检查 | 结果 |
| --- | --- |
| predict | 201 |
| feedback | 201 → worker converted |
| LS task | id=5 |
| 同 Idempotency-Key + 同 payload | 201，返回原 feedback，`report_count=1` |
| 同 Idempotency-Key + 不同 payload | **409 `IDEMPOTENCY_CONFLICT`** |
| dataset publish | 201 |
| model register（权重对象存在 + SHA256 匹配） | 201 |
| switch（admission report/policy/val metrics 校验） | 200，active |
| rollback | 200，active |

## 说明

- 本次 switch 使用的模型权重是**测试用 dummy 文件**，只验证准入流程；正式指标/权重待 B 交付，不能用于报告。
- AdmissionReport 绑定 `model_id`、`dataset_id`、`component_weights`；`metrics.eval_split=val`、`sample_count>=1`。
- 模型注册会读取 MinIO 对象并校验 `weights_sha256`；缺失/不一致拒绝。
- readiness 明确返回：`metadata_store=memory`、`worker=enabled`、`persistence=none (G1 will use PostgreSQL)`。
- G1 闭环未回归：predict→feedback→converted→LS task 5。

## 已知限制

- 元数据仍在内存，重启丢失；下一步 PostgreSQL。
- dummy 权重/准入报告只用于流程验证，不能冒充 B 的正式模型。
- Mock 推理仍 `simulated=true`；真实 adapter 等 B 的组件规格/权重。
- 镜像 tag/默认凭据仍需 G0 前收紧。

## 原始输出

- `summary.json`
