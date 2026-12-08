# IT-05 C-03 Label Studio API 证据

- 日期：2026-11-04
- Label Studio：`heartexlabs/label-studio:latest`，实测版本 **1.23.0**
- 地址：`http://localhost:8081`
- 鉴权：`Authorization: Token <token>`（Bearer 返回 401）
- 范围：公开 REST API 鉴权、项目创建、任务导入、task id 读回、预标注创建

## 一次性本地初始化（环境准备，不是业务数据链路）

本地 LS 初始没有用户/组织。初始化步骤：

1. 用 Label Studio 自带的 `label-studio shell` 创建本地管理员（`admin@dateloop.local`）。
2. 创建组织 `DateLoop`，加入成员，并设置用户 `active_organization`。
3. 开启组织的 legacy API token：`org.jwt.legacy_api_tokens_enabled = True`。
4. 通过 DRF `Token` 生成 40 字符 token，写入 `deploy/.env` 的 `LABEL_STUDIO_API_TOKEN`（不提交）。
5. 把测试项目挂到组织下（否则 task detail 会 500）。

> 说明：项目、任务、预测均通过 Label Studio 公开 REST API 创建；上面的管理员/组织初始化是本地环境 bootstrap，不属于任务导入链路。没有直接写 task/annotation 表。

## Smoke 脚本

```bash
.venv/Scripts/python scripts/ls_smoke.py
```

结果（`labelstudio-smoke.json`）：

| 检查 | 结果 |
| --- | --- |
| health | 200 |
| auth | `Token` scheme |
| project | id=1，title=`DateLoop C-03 Smoke` |
| task | id=3，通过 `POST /api/tasks/` 创建 |
| task 读回 | `GET /api/tasks/3` → 200 |
| external_id | task.data.external_id 与 feedback_id 一致 |
| prediction | 创建成功，id=1 |
| 直接数据库写 task/annotation | 无 |

运行输出：

```json
{
  "base_url": "http://localhost:8081",
  "auth_scheme": "Token",
  "health_status": 200,
  "project_created": false,
  "project_id": 1,
  "project_title": "DateLoop C-03 Smoke",
  "task_id": 3,
  "feedback_id": "fb_C04F8F031602415484008370DB",
  "snapshot_id": "snap_EA8FEC71DBD64C26AE156478AA",
  "task_read_status": 200,
  "external_id_in_task": true,
  "prediction_created": true,
  "prediction_id": 1
}
```

## 踩坑

| 编号 | 现象 | 根因 | 处理 |
| --- | --- | --- | --- |
| P-05-01 | `Authorization: Bearer <token>` 返回 401 | LS 1.23 使用 DRF legacy token | 改用 `Authorization: Token <token>` |
| P-05-02 | 即使 token 正确也 401：`legacy token authentication has been disabled for this organization` | LS 1.23 默认关闭组织的 legacy token | 设置 `org.jwt.legacy_api_tokens_enabled = True` |
| P-05-03 | 项目 `organization_id=None`，`GET /api/tasks/{id}` 返回 500 `'NoneType' object has no attribute 'created_by'` | 项目未挂到组织 | 创建组织、加入成员、设置 `active_organization`，并回填项目组织 |
| P-05-04 | 直接 `Organization.objects.create` 后没有组织 | 需要在 Django shell 里逐条执行；多行 try/except 在交互 shell 中不可靠 | 用单行语句；后续封装 bootstrap 脚本 |
| P-05-05 | 任务 data 使用 data URI 图片 | 当前 `/api/v1/media/{token}` 仍是 501 | C-03 只验证 API 链路；G1 接入签名媒体 URL |

## 下一步

1. 在 FastAPI 实现 `/api/v1/media/{token}` 签名图片流，G1 worker 创建 LS 任务时使用真实图片 URL。
2. 实现 feedback worker：读取 pending feedback → 调 Label Studio API 创建任务 → 写回 `ls_task_id`/`converted`。
3. 把 LS 管理员/组织 bootstrap 固化为 `scripts/ls_bootstrap.sh`，避免新环境重复手工操作。
4. 让 A 使用本地 LS（或 A 自己的实例）确认标签配置与回流字段。
