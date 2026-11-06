# DateLoop 现场演示 Runbook（C 侧）

> 状态：v0.3（2026-11-06）
> 当前限制：推理仍是 Mock（`simulated=true`）；“正确”反馈已持久化为 `confirmed`；准入策略默认 `draft`，切换会被拒绝；轻量化未做；正式模型/指标待 B；A 的 manifest/split 未最终冻结。
> 演示原则：**明确标注 Mock/待完成，不把 Mock 当真实模型，不把 dummy 准入当真实模型指标。**

## 0. 启动与健康检查

```bash
cd deploy
docker compose up -d
docker compose ps -a
curl -sS http://localhost:8080/health/ready
```

期望：

- postgres / minio / label-studio / api healthy；
- `dateloop-migrate` Exited (0)；
- `dateloop-worker` running；
- readiness：`metadata_store=postgres`、`persistence=postgres`、`worker=ok`、`label_studio=ok`。

加载演示用 token（不打印）：

```bash
set -a; . ./.env; set +a
# 后续使用 $INTERNAL_API_TOKEN / $ADMIN_API_TOKEN / $LABEL_STUDIO_API_TOKEN
```

演示前自检（推荐每次启动后执行，失败即非零退出）：

```bash
cd ..
.venv/Scripts/python.exe scripts/e2e_smoke.py
# 证据写入 docs/evidence/IT-17/e2e_smoke.txt
```

该脚本会真实上传图片、提交一次正确反馈与一次有误反馈、等待 worker 转为 `converted`、校验统计增量，并在 draft 策略下确认切换返回 409。注意它会写入演示数据库的反馈表，演示前请使用干净数据卷或把新增记录当作正常演示数据。

## 1. 演示流程（建议 6–8 分钟）

### Step 1：架构与状态（30s）

- 展示 `docs/report/figures/closed_loop.mmd` 渲染图；
- 说明快照、反馈、数据版本、模型版本、部署版本五类状态；
- 展示 readiness，强调 PG 持久化、独立 worker、LS 外部服务。

### Step 2：识别 + 快照（1 min）

优先使用 Gradio：`http://localhost:7860`，上传图片 → 识别，展示检测框、OCR、归一化日期、snapshot_id，并明确显示 `simulated=true`。

API 备选（不依赖 UI）：

浏览器打开 `http://localhost:8080/docs`，用 `/api/v1/predict` 上传图片；或：

```bash
curl -sS -X POST http://localhost:8080/api/v1/predict \
  -H "Authorization: Bearer $INTERNAL_API_TOKEN" \
  -F "file=@sample.png;type=image/png"
```

讲解：返回 `snapshot_id`、检测/OCR/日期；`simulated=true` 明确是 Mock，B 模型接入后替换。

### Step 3：反馈 + 去重 + 幂等（1 min）

优先在 Gradio 中选择“有误”、勾选错误类型、填写改正文本并提交；页面会显示 feedback_id/status/report_count，并刷新统计。

API 备选：

```bash
curl -sS -X POST http://localhost:8080/api/v1/feedback \
  -H "Authorization: Bearer $INTERNAL_API_TOKEN" \
  -H "Idempotency-Key: demo-key-1" \
  -H "Content-Type: application/json" \
  -d '{"snapshot_id":"<snap_id>","error_types":["wrong_character"],"corrected_text":"2026-11-04","reporter_pseudo_id":"anon_demo"}'
```

- 同一 `Idempotency-Key` + 同 payload：返回原反馈（report_count 不增加）；
- 同 key + 不同 payload：409 `IDEMPOTENCY_CONFLICT`；
- 不同 key + 同 dedup：report_count 增加、不重复建任务；
- 打开 `/api/v1/feedback/stats` 展示待处理/统计。

正确反馈（不回流，建议演示一次对比）：

```bash
curl -sS -X POST http://localhost:8080/api/v1/feedback \
  -H "Authorization: Bearer $INTERNAL_API_TOKEN" \
  -H "Idempotency-Key: demo-correct-1" \
  -H "Content-Type: application/json" \
  -d '{"snapshot_id":"<snap_id>","is_correct":true,"error_types":[],"reporter_pseudo_id":"anon_demo"}'
```

- 返回 `status=confirmed`、`priority=0`；
- stats 中 `confirmed` +1，`pending` 不变；
- worker 不会为它创建 LS 任务；`POST /feedback/{id}/sync` 也直接返回原状态。

### Step 4：Worker → Label Studio（1–2 min）

```bash
docker compose logs -f worker
```

- 展示 worker `processed/converted`；
- 打开 `http://localhost:8081`，用 `.env` 里的 LS 管理员账号登录（不要投屏密码）；
- 打开项目 `DateLoop C-03 Smoke`，展示新任务、external_id、预标注/图片；
- 注意：媒体 URL 签名 TTL 1h；过期需重新建任务/重新签名。

### Step 5：PG 持久化（1 min）

```bash
docker compose restart api
docker compose logs --tail=20 worker
curl -sS http://localhost:8080/api/v1/feedback/<feedback_id> -H "Authorization: Bearer $INTERNAL_API_TOKEN"
```

- feedback 仍 converted，ls_task_id 保留；
- stats 仍保留；
- readiness `metadata_store=postgres`、`persistence=postgres`。

### Step 6：准入/切换/回滚（只在有真实模型/报告时演示）

- **当前只有 dummy 权重/报告，不建议作为正式演示**；若必须展示流程，应明确标注“流程演练，非模型性能”。
- 先展示策略：`GET /api/v1/admission/policy` 返回 `status=draft`（仓库默认），此时切换应被拒绝，演示 `409 ADMISSION_POLICY_UNCONFIGURED`；这本身就是“未配置不准入”的证据。
- 只有 B 提供真实 val 阈值、把 `configs/admission_policy.json` 改为 `active` 后，才演示成功切换。
- 期望请求：

```bash
curl -sS -X POST http://localhost:8080/api/v1/deployments/switch \
  -H "Authorization: Bearer $ADMIN_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model_id":"<model_id>","admission_report_uri":"s3://...","admission_policy_version":"admission-v1","operator":"C","reason":"demo"}'
```

- 回滚：`POST /api/v1/deployments/rollback`，展示 `deployment_events` 审计。

### Step 7：轻量化（当前跳过）

- 未做 ONNX/INT8；不要展示任何量化数字；
- B 模型就绪后：导出 ONNX → 验证逐样本一致性 → 测体积/p50/p95 → 写入报告。

## 2. 当前未完成/风险

| 项 | 状态 | 演示处理 |
| --- | --- | --- |
| Gradio 前端 | 基础版已实现 | `http://localhost:7860`；正确/有误均已持久化；生产认证未做 |
| 真实模型 | 未接入 | Mock `simulated=true`；不宣称真实识别 |
| 正式指标 | 待 B | 不填数字；引用 A/B 后续交付 |
| 准入策略 | 默认 draft | 切换必须被拒绝；B 提供阈值后才改 active |
| 轻量化 | 未做 | 跳过；不造假 |
| A 数据/manifest | 未冻结 | 不宣称 v1/正式训练 |
| 媒体 URL | TTL 1h | 演示前现场创建新任务 |
| LS 登录 | `.env` | 不投屏密码 |

## 3. 失败兜底

1. Docker 未启动：`Docker Desktop` + `docker compose up -d`；检查 readiness。
2. LS 不健康：`docker compose logs label-studio`；重建 LS 容器（数据卷保留）。
3. Worker 不处理：`docker compose logs worker`；检查 `LABEL_STUDIO_API_TOKEN`/心跳；可手动 `POST /feedback/{id}/sync`。
4. 网络/端口问题：提前录屏 + 截图证据（`docs/evidence/IT-03`–`IT-11`）。
5. 媒体 404：签名过期；创建新 feedback/task，不展示旧 URL。

## 4. 演示前检查清单

- [ ] `docker compose ps -a` 四服务 healthy、worker running、migrate Exited(0)
- [ ] readiness worker=ok / metadata_store=postgres
- [ ] 准备 2–3 张合法样例图
- [ ] LS 已登录、项目存在、标签配置正确
- [ ] `.env` 可用但不投屏
- [ ] 录屏/截图备份
- [ ] 明确告知观众：Mock/未完成项
