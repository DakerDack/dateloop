# IT-16 契约 v0.3、正确反馈与准入策略证据

- 日期：2026-11-06
- 环境：本机源码测试（契约用系统 Python、API 用 `.venv`）+ 本机 Docker Compose 全栈（postgres/minio/label-studio/api/worker/web）
- 目标：验证 B 于 2026-11-06 确认的组件 I/O、`is_correct` 反馈与 AdmissionPolicy 已落地且可回归

## 测试命令与结果

| 命令 | 结果 | 覆盖 |
| --- | --- | --- |
| `python -m pytest tests/contract -q` | 62 passed | 14 个 schema、14 个示例、OpenAPI |
| `.venv/Scripts/python.exe -m pytest tests/api -q` | 23 passed | 正确反馈、准入策略、切换/回滚、去重/幂等 |
| `python scripts/validate_manifest.py contracts/examples/manifest.json` | OK manifest (1 rows) | manifest schema + 语义检查 |
| `python scripts/validate_manifest.py contracts/examples/candidate_pool.json` | OK candidate_pool (1 rows) | 候选池条件字段 |

负例（脚本返回 exit 1）：

- 重复 `sample_id` → `duplicate sample_id ... at rows[0] and rows[1]`；
- 同一 `group_id` 跨 `train/val` → `group_id ... crosses splits ['train', 'val']: leakage risk`。

## 新增/修改的关键断言

| 测试 | 断言 |
| --- | --- |
| `test_correct_feedback_persists_without_ls_task` | 201；`status=confirmed`；`priority=0`；stats `confirmed=1,pending=0`；`list_due_feedback()` 为空；`sync` 仍返回 confirmed |
| `test_correct_feedback_rejects_error_types` | `is_correct=true` + 非空 error_types → 422 |
| `test_admission_policy_endpoint_returns_active_policy` | admin 200；internal token 403 |
| `test_switch_rejects_draft_policy` | 仓库 draft 策略 → 409 `ADMISSION_POLICY_UNCONFIGURED` |
| `test_switch_rejects_unconfigured_thresholds` | active 但阈值为 null → 409 `ADMISSION_POLICY_UNCONFIGURED` |
| `test_switch_rejects_below_threshold` | mAP50/OCR 低于阈值 → 409 `ADMISSION_BELOW_THRESHOLD` |

## Docker Compose 全栈实测（2026-11-06）

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 服务状态 | api/postgres/minio/label-studio healthy；migrate Exited(0)；worker/web running | `compose-health.txt` |
| readiness | database/object_store/label_studio/model/worker ok；`metadata_store=postgres`、`persistence=postgres` | `compose-health.txt` |
| 策略接口 | `GET /admission/policy`（admin）返回 `admission-draft-v1`、`status=draft`；internal token 403 | `compose-health.txt` |
| 策略挂载 | `configs/admission_policy.json` 通过 `../configs:/app/configs:ro` 生效 | `compose-health.txt` |
| 正确反馈 | 201，`status=confirmed`、`priority=0`、`ls_task_id=null`；sync 后仍 confirmed | `feedback-flow.txt` |
| 有误反馈 | 201 pending → 6s 内 `converted`，`ls_task_id=12`；Label Studio 任务数 11→12 | `feedback-flow.txt` |
| 统计 | `confirmed=1`、`converted=7`、`pending=0`；confirmed 不产生 rtask | `feedback-flow.txt` |
| PostgreSQL | `feedback` 8 条（confirmed 1 + converted 7），`rtask` 7 条 | `feedback-flow.txt` |
| 准入拒绝 | draft 策略下 switch 返回 `409 ADMISSION_POLICY_UNCONFIGURED` | `switch-draft-rejection.txt` |

## 未验证 / 待补证据

- 真实模型推理与 admission report（等 B 的权重与 val 阈值）；
- 策略改为 `active` 后的成功切换（需要真实 val 指标，不能用占位报告）；
- A 的正式 manifest 经 `validate_manifest.py --check-objects` 实跑（等对象路径规则）。

## 说明

本目录记录的是源码测试与本地 Compose 实测证据，不包含任何真实模型指标、Token、.env 或原始数据。
