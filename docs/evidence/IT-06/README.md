# IT-06 G1 最小闭环证据

- 日期：2026-11-04
- 环境：本机 Docker Compose（postgres/minio/label-studio/api 均 healthy）
- 链路：predict → feedback → background worker → Label Studio task → signed media

## 实现

- `apps/api/app/media.py`：HMAC 签名媒体 token（默认 TTL 3600s）
- `apps/api/app/worker.py`：pending feedback → Label Studio `POST /api/tasks/` → converted
- `apps/api/app/api.py`：
  - `GET /api/v1/media/{token}`：校验签名后从 MinIO 流式返回图片
  - `POST /api/v1/feedback/{feedback_id}/sync`：手动触发单个反馈同步
- `apps/api/app/main.py`：worker 后台线程（`WORKER_ENABLED=true`，间隔 3s）
- `deploy/docker-compose.yml`：worker/media/LS project 配置
- `tests/api/test_worker.py`：媒体签名、worker 成功/失败重试/拒绝

## 实测结果

| 检查 | 结果 |
| --- | --- |
| predict | 201，snapshot 创建 |
| feedback | 201，status=pending |
| worker | 3s 内转为 converted |
| feedback.ls_task_id | 4 |
| LS task | id=4，external_id 与 feedback_id 一致 |
| 签名媒体 | 200，`image/png`，133 bytes |
| 直接写 LS task/annotation 表 | 无（worker 走公开 API） |

原始输出：

- `predict.json`
- `feedback.json`
- `task.json`
- `media-check.json`
- `summary.json`

## 踩坑

| 编号 | 现象 | 根因 | 处理 |
| --- | --- | --- | --- |
| P-06-01 | feedback 返回 422 | `reporter_pseudo_id` 要求 `anon_` 后至少 4 字符，`anon_g1` 只有 2 | 改用 `anon_g1test` |
| P-06-02 | worker 不消费 pending | 内存 store + 后台线程未启用/无 LS token | Compose 设 `WORKER_ENABLED=true`，API 重启加载 `LABEL_STUDIO_API_TOKEN` |
| P-06-03 | LS task 图片打不开 | 媒体 URL 必须能从浏览器访问 | 用 `MEDIA_BASE_URL` 生成 `http://localhost:8080/api/v1/media/<token>`；G1 仅本地演示 |
| P-06-04 | 服务重启后 feedback/task 丢失 | 元数据仍在内存 store | 下一步换 PostgreSQL；当前只用于本机演示 |
| P-06-05 | 签名媒体 URL 带令牌 | HMAC token 默认 TTL 1h、dev secret | 演示前轮换 secret；证据中的 URL 已过期/仅本地 |

## 说明

- 当前 worker 在 API 进程内后台线程运行，单实例；G1 后续可拆独立 worker。
- 失败重试：`failed` 状态 + 指数退避，5 次后 `rejected`；有单元测试。
- 媒体 token 校验使用 `hmac.compare_digest`，不接受任意路径。
- 任务数据通过 `external_id` 幂等；Label Studio 本身不强制唯一，C 侧后续需去重。
- 仍需 B/A 评审 PR #3/#4，A 确认标签配置，B 交付真实 ONNX 模型。
