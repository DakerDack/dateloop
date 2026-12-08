# IT-17 验收加固证据：旧数据迁移、一键 E2E、CI 与 UI

- 日期：2026-11-06
- 环境：本机源码测试（契约用系统 Python、API/单测用 `.venv`）+ 本机 Docker Compose 全栈（postgres/minio/label-studio/api/worker/web）
- 目标：修复旧 model payload 的 `pad_stage` 兼容问题；提供可重复的一键端到端冒烟；建立 CI 门禁；补齐新 UI 截图；确认原生适配器 fail-closed。

## 自动化测试

| 命令 | 结果 | 覆盖 |
| --- | --- | --- |
| `python -m pytest tests/contract` | 62 passed | 14 schema、14 示例、OpenAPI |
| `.venv/Scripts/python.exe -m pytest tests/api tests/unit` | 39 passed | 31 API + 8 adapter |
| `.venv/Scripts/python.exe scripts/e2e_smoke.py` | PASS（连续两次） | predict → 两种反馈 → worker → stats → policy → draft 拒绝 |

完整输出见 `tests.txt`；总计 101 项测试。

## Alembic 0002 旧 payload 迁移

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| `alembic current` | `0002 (head)` | `alembic-0002.txt` |
| 迁移后模型行 `pad_stage` | `["pixel_domain", "normalized_tensor"]` | `alembic-0002.txt` |
| 对已迁移行再执行 | 无变化（幂等） | 本轮实测 |
| `downgrade 0001` | column 路径为空数组 | 本轮实测 |
| `upgrade head` | 恢复两个 pad_stage | 本轮实测 |
| 迁移后 `POST /api/v1/predict` | 201，快照字段完整，`simulated=true` | 本轮实测 |

迁移只改 `objects` 中 `object_type='model'` 的 JSONB 行，用参数化 SQL 写回；不修改 schema、不触碰其他对象类型。

## 一键 E2E（2026-11-06 两次运行）

步骤与断言：

1. `GET /health/ready` → 200，`metadata_store=postgres`、`persistence=postgres`；
2. `POST /api/v1/predict` → 201，返回 snapshot/model/deployment，`simulated=true`；
3. `GET /api/v1/predictions/{id}` → 快照哈希与 parsed_output 不变；
4. 正确反馈 → 201，`confirmed`、`priority=0`、`ls_task_id=null`；
5. 有误反馈（`wrong_character` + 改正文本）→ 201，初始 `pending`；
6. worker 轮询 → `converted`，`ls_task_id` 非空（两次分别为 13、15）；
7. `GET /feedback/stats` → `confirmed` 与 `converted` 各 +1，绝对值为 confirmed 4、converted 10；
8. `GET /admission/policy`（admin）→ `admission-draft-v1`、`status=draft`、阈值全 null；
9. `POST /deployments/switch` → `409 ADMISSION_POLICY_UNCONFIGURED`。

每次运行生成唯一随机图片，避免 `dedup_key` 把两次冒烟合并；draft 拒绝所需的 admission report 仅上传到 `s3://dateloop/e2e/<run_id>/admission_report.json` 供校验，不写数据库、不改变 active 部署。

完整结果见 `e2e_smoke.txt` 与 `e2e_smoke.json`。

## Gradio UI 截图

| 文件 | 内容 |
| --- | --- |
| `ui-home.png` | 首页与真实反馈统计 |
| `ui-predict.png` | 上传图片、检测框、OCR、snapshot_id、`simulated=true` |
| `ui-feedback-correct.png` | “正确”反馈：`status=confirmed`，提示不会创建 LS 任务 |
| `ui-feedback-error.png` | “有误”反馈：`status=pending`、`priority=4.00`、错误类型计数 +1 |
| `ui-stats.png` | worker 同步后刷新：`pending=0`、`converted` 增加 |
| `ui-deployment.png` | draft 策略版本/状态/阈值，以及当前模型与部署 |

截图中的推理均为 Mock，报告与演示不得把这些框/OCR 当作真实模型效果。

## CI 与适配器骨架

- `.github/workflows/ci.yml`：Python 3.12，安装 `apps/api/requirements.txt` + `requirements-dev.txt`，运行契约测试、API/适配器测试与 manifest 示例校验。首次远端运行 **success**：run [42211658164](https://github.com/DakerDack/dateloop/actions/runs/42211658164)。
- `services/inference/adapters/native.py`：要求 detector+recognizer、本地产物路径与 B 确认的 runtime；`load()`/`predict()` 未就绪时抛 `AdapterUnavailable`，不返回占位结果、不回退 Mock。
- 8 个适配器单测覆盖未知后端、缺组件、缺路径、缺文件、错误 runtime、未加载预测。

## 公开仓库敏感信息审计

| 检查 | 结果 |
| --- | --- |
| 跟踪文件含 `.env`/token/私钥/权重 | 无（仅 `.env.example` 占位符） |
| 跟踪文件 > 2 MB | 无 |
| Git 历史中的 PAT/私钥模式 | 0 命中 |
| 证据中的 Bearer/密码 | 仅早期文档占位符 `dev-internal-token` |
| 本地开发默认口令 | `dateloop_dev_password`，仅用于本机 Compose，不是生产凭据 |

## 未验证 / 待补证据

- ~~GitHub Actions 首次远端运行结果~~：已通过（run [42211658164](https://github.com/DakerDack/dateloop/actions/runs/42211658164)，commit `f1d5207`）；
- 真实权重下的 native adapter 与延迟/体积基准（等 B）；
- active 策略下的成功切换/回滚（等 B 的 val 阈值）；
- A 正式 manifest 的 `--check-objects` 实跑（等对象路径规则）。

## 说明

本目录只包含脱敏后的 ID、HTTP 状态、计数与 UI 截图，不包含 Token、`.env`、原始数据或模型权重。
