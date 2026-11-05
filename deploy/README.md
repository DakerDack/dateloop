# DateLoop Local Environment

本目录提供本机 Docker Compose 基线：PostgreSQL、MinIO、Label Studio、FastAPI 空壳。
**当前只实现 `/health` 与 `/health/ready`，不包含业务接口。**

## 前置条件

- Docker Desktop 已启动（本机 WSL2 可用）。
- 端口 `8080`、`8081`、`9000`、`9001` 空闲。
- 本地已有其他 Compose 项目（如 `muti_tagent`）时不要删除；本项目使用独立
  `dateloop` 项目名、`dateloop-net` 网络和独立数据卷。

## 启动

```bash
cd deploy
cp .env.example .env      # 可选；不复制也会使用 Compose 默认值
docker compose up -d --build
docker compose ps
```

首次启动需要拉取镜像，Label Studio 首次启动较慢（通常 1–2 分钟）。

## 访问

| 服务 | 地址 | 说明 |
| --- | --- | --- |
| FastAPI | http://localhost:8080/health | 存活 |
| FastAPI readiness | http://localhost:8080/health/ready | DB/MinIO/LS 检查 |
| FastAPI docs | http://localhost:8080/docs | OpenAPI |
| Gradio UI | http://localhost:7860 | 识别/反馈/统计/部署管理 |
| Label Studio | http://localhost:8081 | 首次进入需创建管理员 |
| MinIO Console | http://localhost:9001 | 使用 `.env` 中的 root 账号 |

## Label Studio 本地管理员

本机 Label Studio 首次启动时没有用户。C-03 的初始化方式与踩坑见
`docs/evidence/IT-05/README.md`：

- 创建本地管理员/组织；
- 开启组织的 legacy API token（LS 1.23 默认关闭）；
- 把项目挂到组织下；
- token 写入 `deploy/.env` 的 `LABEL_STUDIO_API_TOKEN`（不提交）。

API 鉴权使用 `Authorization: Token <token>`，不是 Bearer。

## 常用命令

```bash
docker compose logs -f api
docker compose restart api
docker compose down          # 保留数据卷
docker compose down -v       # 删除数据卷（不可恢复）
```

## 验收

```bash
curl -fsS http://localhost:8080/health
curl -fsS http://localhost:8080/health/ready
```

期望：

- `/health` 返回 `200`；
- `/health/ready` 中 `database`、`object_store` 为 `ok`；
- Label Studio 未启动时 `label_studio` 显示 unavailable，但整体仍可返回 200；
- `docker compose ps` 中 postgres/minio/api 为 healthy。

## 已知问题

- 首次拉取 Label Studio 镜像可能较慢；本机 Docker 已配置镜像源。
- Label Studio 首次启动会初始化数据库，期间 `/health` 可能暂不可用。
- 本机 C 盘剩余空间有限；如镜像占用过大，先 `docker system df` 再清理。
- 不要把 `.env` 提交到仓库；`.gitignore` 已忽略 `.env`/`.env.*`。
