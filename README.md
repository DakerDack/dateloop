# DateLoop

面向商品包装日期喷码的**反馈驱动识别与持续进化系统**：检测日期区域 → OCR 识别与结构化 → 用户反馈 → 重标注回流 → 数据版本 → 再训练 → 模型注册/准入 → 切换/回滚。

> 当前状态（2026-12）：Docker API 默认仍为 **Mock**（`simulated=true`）；本机 native API/镜像外 conda 运行时提供真实 V0/V1（`simulated=false`）。V1 已正式冻结（`ds_01M85…`）并完成条件式本地非 active 注册；默认 admission policy 仍 `draft`，本机教学演示使用独立 demo-active 副本。V0→V1→V0 真实切换/回滚、API/UI→PG→worker→Label Studio 反馈闭环已在本机实测；最终 active 恢复 V0。ONNX detector 轻量化对比未获得压缩/整体提速收益（见 `docs/evidence/IT-64/`）。演示时必须区分 Mock 与 native。

## 目录

```text
apps/api/          FastAPI 服务、PostgreSQL store、反馈 worker、Alembic 迁移
apps/web/          Gradio 前端（识别/反馈/部署管理）
contracts/         JSON Schema、示例、OpenAPI
configs/           准入策略等版本化配置
deploy/            docker-compose 与启动说明
docs/              架构、数据契约、演示 runbook、报告草稿、迭代证据
scripts/           契约生成、Label Studio smoke、manifest 校验、一键 E2E
tests/             契约测试（tests/contract）与 API 测试（tests/api）
```

## 快速启动（本机 Docker）

```bash
cd deploy
cp .env.example .env      # 按需修改，不要把 .env 提交到 Git
docker compose up -d
docker compose ps -a
curl -sS http://localhost:8080/health/ready
```

入口：

- Gradio：<http://localhost:7860>
- API 文档：<http://localhost:8080/docs>
- Label Studio：<http://localhost:8081>
- MinIO 控制台：<http://localhost:9001>

## 本地测试

```bash
python -m pip install -r apps/api/requirements.txt -r requirements-dev.txt -r apps/web/requirements.txt
python -m pytest tests/contract -q
python -m pytest tests/api tests/unit -q
```

当前基线：C 侧为 **55 个契约测试 + 107 个 API/单测 = 162**；仓库 main 还包含 B 的 loader/evolution 测试，由 GitHub Actions 运行（`CI` 与 `B loader-smoke preflight`）。

## 一键 E2E（需要 Compose 已启动）

```bash
python scripts/e2e_smoke.py
```

依次执行 readiness → predict → 快照读回 → 正确反馈 → 有误反馈 → worker `converted` → 统计增量 → 准入策略 → draft 切换拒绝；结果写入 `docs/evidence/IT-17/`，任一步失败返回非零。

## 关键设计

- **不可变预测快照**：反馈前保存原图（内容寻址）与 raw/parsed 输出，反馈只引用 `snapshot_id`。
- **反馈二分**：`is_correct=true` 落库为 `confirmed`，不建 Label Studio 任务；有误反馈经去重/优先级进入 worker。
- **版本化准入**：`configs/admission_policy.json` 默认 `draft`，阈值由 B 提供；未配置或低于阈值时切换返回 409。
- **锁定测试集隔离**：准入与切换只读 `val`；`locked_test` 不参与训练、调参、模型选择或准入。
- **manifest 拆分**：已标注 train/val/locked_test 与候选池分别成清单，强制 `group_id` 且禁止跨 split。
- **可追溯**：`dataset_id + config_hash + git_commit + weights_sha256`，配合环境锁与评估脚本 commit。
- **升级不破坏旧数据**：Alembic `0002` 为历史 model payload 补 `pad_stage`，可幂等执行与回退。
- **原生推理 fail-closed**：`services/inference/adapters/native.py` 在权重/前后处理未就绪时显式报错，不回退 Mock、不伪造结果。

## 校验 manifest

```bash
python scripts/validate_manifest.py path/to/manifest.json
python scripts/validate_manifest.py path/to/candidate_pool.json --kind candidate_pool
python scripts/validate_manifest.py path/to/manifest.json --check-objects   # 需要 MINIO_* 环境变量
python scripts/validate_manifest.py path/to/manifest.json --annotations-dir path/to/annotations  # 核心字段哈希
```

## 文档

- 数据契约：`docs/contracts/data_contract_v1.md`
- 闭环架构：`docs/architecture/closed_loop.md`
- 演示手册：`docs/demo/runbook.md`
- 组内数据共享与 ID 约定：`docs/data-sharing.md`
- 原生适配器接口：`docs/native_adapter_interface.md`
- 迭代记录：`DateLoop_迭代记录.md`（仓库外）与 `docs/evidence/`

## 安全

仓库不包含 `.env`、Token、原始数据或模型权重。公开前请执行敏感信息检查；权重通过 MinIO/S3 交付。
