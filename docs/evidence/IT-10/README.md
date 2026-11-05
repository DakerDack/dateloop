# IT-10 镜像固定与凭据轮换证据

- 日期：2026-11-05
- 目标：落实 B 评审的镜像 tag/默认凭据要求；不把密钥提交到 Git。
- 前置备份：`D:\人工智能大作业\dateloop-backups\20261105`（PG dump + MinIO data）

## 镜像固定（digest）

| 服务 | 固定版本/镜像 |
| --- | --- |
| PostgreSQL | `postgres@sha256:0cefaabd...`（16-alpine） |
| MinIO | `minio/minio@sha256:14cea493...`（RELEASE.2025-09-07T16-13-09Z） |
| Label Studio | `heartexlabs/label-studio@sha256:afcc516a...`（1.23.2） |

Compose 已按 digest 重建，`docker compose ps` 显示 digest 引用。

## 凭据轮换

- PostgreSQL `dateloop` 用户密码：先 `ALTER USER`，再更新 `.env`；
- MinIO root 密码：更新 `.env` 并重建容器，数据卷保留；
- `INTERNAL_API_TOKEN` / `ADMIN_API_TOKEN` / `MEDIA_SIGNING_SECRET` 全部轮换；
- Label Studio token/管理员密码保持原值（未在本次轮换）；
- `deploy/.env` 已忽略（`git check-ignore` 确认），仓库只保留 `.env.example` 占位符。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| 四服务 | healthy（LS/MinIO/PG/API） |
| readiness | database/object_store/label_studio=ok；metadata_store=postgres；worker=enabled |
| 轮换前 feedback | 200，仍 converted |
| 新唯一 feedback | converted，LS task 7 |
| 新任务媒体 | 200，image/png |
| 同 key 同 payload | 201，report_count=1 |
| 同 key 不同 payload | 409 `IDEMPOTENCY_CONFLICT` |

原始输出：`summary.json`、`summary-unique.json`。

## 注意

- 轮换 `MEDIA_SIGNING_SECRET` 后，**旧 LS 任务的媒体 URL 会失效**（task 6 的旧签名 URL 返回 404）。图片本身仍在 MinIO；旧任务需要重新导入/重新签名才能显示。
- 演示时使用新任务的媒体 URL，或保持 secret 不变。
- `reporter_pseudo_id` 仍需满足 `anon_` 后 ≥4 字符（本次先用 `anon_rot` 触发 422，后改 `anon_rotx`）。

## A 协调

已创建 Issue #5 并 @ryeyen，附 A 侧数据/manifest/split/Label Studio 确认清单。
