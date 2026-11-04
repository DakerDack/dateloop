# IT-04 C-01 API 接口证据

- 日期：2026-11-04
- 环境：本机 Docker Compose（postgres/minio/label-studio/api 均 healthy）
- 范围：Pydantic 模型、最小业务路由、内存 store、MinIO 图片存储、mock 推理
- 明确限制：当前推理是 mock（`simulated=true`）；元数据在内存，重启丢失；G1 换 PostgreSQL + 真实模型

## 自动化测试

```bash
.venv/Scripts/python -m pytest tests/api -q
```

结果：**9 passed**。覆盖：

- `/health`、request id；
- 未认证 401；
- predict 上传图片、按 sample_id 二次预测；
- snapshot 读取；
- feedback 去重合并（report_count 1→2）；
- feedback 统计；
- dataset publish → model register → switch → rollback → audit；
- ModelVersion 双组件校验；
- 非法图片 422；
- 请求校验错误格式。

原始输出：`api-tests.txt`。

## 真实链路（Docker + MinIO）

```bash
curl -X POST http://localhost:8080/api/v1/predict \
  -H "Authorization: Bearer dev-internal-token" \
  -F "file=@sample.png;type=image/png"
```

结果：

| 检查 | 结果 |
| --- | --- |
| predict | 201，`simulated=true`，`parse_status=success` |
| snapshot | 可通过 `/api/v1/predictions/{id}` 读取 |
| feedback 首次 | 201，`report_count=1`，`priority=4.0` |
| feedback 重复 | 201，同一 `feedback_id`，`report_count=2`，`priority≈4.585` |
| stats | `pending=1`，按错误类型计数正确 |
| openapi | 200，18 个 paths，包含 predict/switch |
| MinIO | 图片与 raw_output 写入成功（预测成功即证明） |

原始输出：

- `predict.json`
- `feedback-request.json`
- `feedback-1.json`
- `feedback-2.json`
- `stats.json`
- `openapi.json`

## 说明

- 反馈状态停留在 `pending`；Label Studio 回流 worker 是 G1 内容。
- `ls_project_id=local`、`ls_task_id=null` 是预期的待同步状态。
- 运行时 OpenAPI 由 FastAPI 生成，与 PR #3 的契约草案需在合并后对齐字段差异。
- 当前 `dateloop-api` 容器使用内存 store；重启后自检 mock 数据会重新种子化，已提交反馈丢失。
