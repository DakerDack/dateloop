# IT-08 G1 PostgreSQL 持久化证据

- 日期：2026-11-04
- 实现：`PostgresStore`（objects JSONB + feedback_index + idempotency + system_state）
- 切换：`STORE_BACKEND=postgres`；`MemoryStore` 保留给单元测试
- 环境：本机 Docker Compose；API 重启验证

## 验证结果

| 检查 | 结果 |
| --- | --- |
| 重启前 feedback | converted，LS task 6 |
| API 重启后 GET feedback | 200，仍为 converted，ls_task_id=6 |
| stats 重启后 | converted=1，wrong_character=1，avg_priority=4.0 |
| 同 Idempotency-Key + 同 payload（重启后） | 201，report_count=1 |
| 同 Idempotency-Key + 不同 payload（重启后） | 409 `IDEMPOTENCY_CONFLICT` |
| 签名媒体 URL（重启后） | 200，image/png |
| readiness | `metadata_store=postgres`、`persistence=postgres`、`worker=enabled` |

原始输出：

- `state.json`（重启前）
- `summary.json`（重启后）

## 实现说明

- `objects(object_type, object_id, payload jsonb, created_at, updated_at)` 保存 Sample/Snapshot/Feedback/RTask/Dataset/Model/Deployment/Event 的契约 JSON。
- `feedback_index` 索引 `dedup_key`、status、priority、next_retry_at，供 worker 领取。
- `idempotency` 持久化 Idempotency-Key 与 payload hash；重启后冲突仍返回 409。
- `system_state` 保存 active_deployment_id；重启后 mock seed 不会重复创建。
- 图片/raw_output 仍在 MinIO；PG 只存元数据。

## 已知限制

- 当前用 `CREATE TABLE IF NOT EXISTS` bootstrap；后续应换成 Alembic migration。
- `objects` JSONB 便于快速闭环；如需复杂查询，可再拆专用表。
- worker 仍为 API 进程内单实例；多实例需 `FOR UPDATE SKIP LOCKED` 与独立 worker。
- 重启后 worker 会继续处理 pending/failed，但当前没有专门的 worker 健康指标。

## 下一步

1. Alembic migration / schema version。
2. 独立 worker 与 `SKIP LOCKED` 领取。
3. 固定镜像 tag、替换默认凭据。
4. 接 B 的原生 YOLO/PP-OCR adapter。
