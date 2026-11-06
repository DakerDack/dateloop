# IT-16 契约 v0.3、正确反馈与准入策略证据

- 日期：2026-11-06
- 环境：本机源码测试（未启动 Docker）；契约测试用系统 Python，API 测试用 `.venv`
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

## 未验证 / 待补证据

- Docker Compose 全栈（Docker Desktop 未启动）；
- 真实 Label Studio 任务创建（策略/反馈测试均用 fake/memory store）；
- 真实模型推理与 admission report（等 B 的权重与 val 阈值）。

## 说明

本目录记录的是**源码级测试证据**，不包含任何真实模型指标、Token、.env 或数据。
