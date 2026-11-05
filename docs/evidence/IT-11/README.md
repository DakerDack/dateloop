# IT-11 Alembic 迁移与独立 worker 证据

- 日期：2026-11-05
- 目标：用 Alembic 管理 schema；worker 从 API 进程拆出为独立服务，使用 `FOR UPDATE SKIP LOCKED` 领取。
- 环境：本机 Docker Compose；PostgreSQL 已有 G1 数据

## Alembic

- `apps/api/alembic.ini` + `apps/api/migrations/`
- 初始迁移 `0001_initial`：objects / feedback_index / idempotency / system_state + 索引
- `migrate` 服务运行 `alembic upgrade head`，完成后 API/worker 才启动
- 实测：

```text
alembic current -> 0001 (head)
alembic history -> <base> -> 0001 (head), initial DateLoop metadata schema
```

- 迁移对已有表使用 `IF NOT EXISTS`，现有 G1 数据未丢失。
- `PostgresStore` 不再创建表；启动时若 `objects` 不存在会报错要求先迁移。

## 独立 worker

- `apps/api/app/worker_main.py`：独立循环，写 heartbeat，处理 pending/failed。
- `PostgresStore.claim_due_feedback`：CTE + `FOR UPDATE SKIP LOCKED` 原子领取。
- API `main.py` 已移除进程内 worker 线程。
- Compose `worker` 服务：同一镜像，`python -m app.worker_main`，无端口。
- readiness 从 `system_state.worker_heartbeat` 判断：`worker=ok`。

## 实测结果

| 检查 | 结果 |
| --- | --- |
| migrate | Exited (0)，alembic 0001 |
| worker | running，日志 `worker started; interval=3s` |
| 新 feedback | converted，LS task 8 |
| 新任务媒体 | 200 image/png |
| 同 key 同 payload | report_count=1 |
| 同 key 不同 payload | 409 IDEMPOTENCY_CONFLICT |
| readiness | worker=ok、metadata_store=postgres、persistence=postgres |

原始输出：`summary.json`。

## 踩坑

- Docker 镜像构建（新增 alembic/SQLAlchemy）本次耗时约 **14 分钟**，PyPI 下载很慢；后续可加 pip 镜像/构建缓存，避免超时。
- `migrate` 是一次性服务，`docker compose ps -a` 显示 `Exited (0)` 属正常。
- 初始迁移用 `IF NOT EXISTS` 兼容旧表；后续 schema 变更应新增版本迁移，不要修改 0001。
- worker 领取后若进程崩溃，记录可能停在 syncing；后续可加 stale-syncing 恢复。
- worker 没有独立 healthcheck，健康通过 heartbeat + readiness 体现。
- 当前 API 测试仍使用 MemoryStore；Postgres 路径由本次 Docker 实测覆盖。

## 下一步

1. 等 A 回复 Issue #5、B 复审 PR #3/#4。
2. 接 B 的原生 YOLO/PP-OCR adapter。
3. 报告与答辩材料。
