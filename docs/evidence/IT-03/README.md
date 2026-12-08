# IT-03 本机 Compose 基线证据

- 日期：2026-11-04
- 环境：Windows 11 + Docker Desktop / WSL2
- Compose 项目：`dateloop`（`deploy/docker-compose.yml`）
- 服务：PostgreSQL 16、MinIO、Label Studio、FastAPI 空壳

## 验收命令

```bash
cd deploy
docker compose up -d --build
docker compose ps
curl -fsS http://localhost:8080/health
curl -fsS http://localhost:8080/health/ready
curl -fsS -o /dev/null -w '%{http_code}\n' http://localhost:8081/health
```

## 结果

| 检查 | 结果 |
| --- | --- |
| postgres | healthy |
| minio | healthy |
| label-studio | healthy（`/health` 200） |
| api | healthy |
| `/health` | `{"status":"ok","service":"dateloop-api","version":"0.1.0"}` |
| `/health/ready` | `database=ok`, `object_store=ok`, `label_studio=ok`, `model=not_loaded` |
| 端口绑定 | 8080/8081/9000/9001 均绑定 `127.0.0.1` |
| 资源占用 | LS ~259 MiB、API ~61 MiB、PG ~44 MiB、MinIO ~85 MiB |

原始输出见同目录：

- `compose-ps.txt`
- `health.json`
- `ready.json`
- `label-studio-health.txt`
- `docker-stats.txt`
- `compose-ls.txt`

## 隔离说明

- 本机已有 `muti_tagent` 项目；其 `xizhi` 容器在本次操作前约 20 小时已退出
  （ExitCode 143），`mysql80` 仍在运行。DateLoop 未启动、停止或删除该项目。
- DateLoop 使用独立项目名 `dateloop`、独立网络 `dateloop-net`、独立数据卷。
- 当前 API 只有 `/health` 与 `/health/ready`，没有业务接口或模型推理。

## 已知限制

- `label-studio:latest`、`minio/minio:latest` 未固定版本；G0 前应固定到具体 tag。
- `model=not_loaded` 是预期状态；真实模型在 B 交付 ONNX 后接入。
- 本机使用 Compose 默认开发密码；对外演示前必须改用 `.env` 中的强密码。
- Label Studio 首次启动需要初始化数据库，可能需要 1–2 分钟。
