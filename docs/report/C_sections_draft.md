# DateLoop 报告 C 侧章节草稿（在线系统、反馈回流与部署）

> 状态：草稿 v0.5（2026-12-08，最终验收状态）
> 作者：成员 C
> 边界：本文件只覆盖 C 负责/主笔的“系统设计（架构、数据流、数据契约、反馈链路、部署与回滚）”“在线服务与反馈回流”“讨论与局限”。数据与冷启动由 A 主笔，模型进化与归因由 B 主笔。
> 原则：**已实现/未实现严格区分**。Docker API 默认仍是 Mock（`simulated=true`）；真实 V0 已注册、准入，V1 已正式冻结并在 B 条件式批准下完成本地非 active 注册；真实推理通过 `INFERENCE_BACKEND=native` 返回 `simulated=false`。默认 `configs/admission_policy.json` 仍为 draft；外部生产部署未授权；模型轻量化仍未完成。

**关键数字（2026-12-08）**

| 项目 | 结果 |
| --- | --- |
| 测试 | 55 契约 + 107 API/单测 = **162** |
| V0 正式数据 Gate 2 | 7,289 对象逐字节 SHA、1,767 行、0 错误 |
| V1 Active 增量 Gate 2 | 36/36 远端 GET+SHA；prefix GET 前后 36/36；父 1,767 行；locked_test 读取 0 |
| V0 C-side val | 177 图 / 191 GT / 164 E2E 完全匹配 / 140 整图全对 |
| V1 Active val | **169/191 E2E** / 143 整图全对；mAP50 0.98772；OCR GT-crop 183/191、CER 0.004343 |
| 正式注册 | V1 `mdl_08DDEGSSG1A…`，`status=registered`；admission 本地 demo `passed`；默认 policy draft |
| 真实切换 | V0→V1→V0 API+DB+native+UI **PASS**；最终 active V0；V1 deployments `rolled_back` |
| CPU 延迟 | V0 p95 664 ms；V1 p95 **612.3 ms**（本机 CPU, batch1, warmup5, 30 runs） |
| 反馈闭环 | API + Gradio UI → worker → LS task 19/20 → review/correct；rtask synced；未重训 |

### 最终验收状态（2026-12-08）

| 验收项 | 状态 | 证据 |
| --- | --- | --- |
| V0 数据 Gate 2 | PASS | `docs/evidence/IT-24/` |
| V0 native 真机 + fail-closed | PASS | `docs/evidence/IT-36/` |
| V1 数据冻结 + strict Gate 2 | PASS（A 补签父版、C 复核） | `docs/evidence/IT-48/`、`docs/handoff/v1-active/` |
| V1 模型 staging/双目录/API 失败路径 | PASS（B 技术接受） | `docs/evidence/IT-46`、`IT-47`、`IT-50` |
| V1 条件式本地注册 + admission evaluator | PASS | `C_local_registration_receipt_20261207.json` |
| V0→V1→V0 实机切换/回滚 | PASS（B 确认 `SWITCH_E2E`） | `C_switch_e2e_receipt_20261207.json` |
| API/UI/DB 反馈闭环 | PASS（未重训） | `C_feedback_loop_20261208.json` |
| 默认 admission policy | **仍 draft** | `configs/admission_policy.json` |
| 外部生产部署 | **未授权** | — |
| 模型轻量化 | **未做** | 无对照数字，不填估算 |

---

## 3. 系统设计

### 3.1 设计目标与约束

DateLoop 的目标不是单次训练一个模型，而是构建一条**可运行、可度量、可追溯、可复现**的数据闭环：商品包装日期区域检测 → OCR 识别与结构化 → 用户反馈 → 重标注回流 → 数据版本 → 再训练 → 模型注册与部署。课程评分将闭环架构、在线服务与反馈回流合计占 40%，且要求至少一个历史模型可由「数据集版本 + 训练配置 + 代码版本」重放，锁定测试集不得用于训练、调参或准入。

设计约束包括：

1. Label Studio 作为外部标注服务，只能通过公开 REST API/ML Backend 交互，不直接修改其数据库；
2. 预测快照必须在用户反馈前留存，且不可被后续模型覆盖；
3. 数据版本、模型版本、部署版本之间必须可引用、可审计；
4. 本机 32 GB 内存 + RTX 4070 为主演示环境；阿里云 2C2G 仅作备份，不把 Label Studio 与推理同时压到 2 GiB 内存；
5. V0 使用 B 确认的 YOLOv8n + PP-OCRv5_mobile_rec **原生权重**；ONNX 作为后续导出目标，不作为 V0 前置。

### 3.2 闭环总体架构

（图：`docs/report/figures/closed_loop.mmd`）

闭环由五个角色/边界组成：

| 边界 | 负责方 | 职责 |
| --- | --- | --- |
| 浏览器/用户 | 用户、标注员 | 上传图片、查看结果、提交错误反馈 |
| 在线服务 | C | FastAPI、Gradio UI、推理适配、快照、反馈、回流 worker、部署管理 |
| 标注平台 | A | Label Studio 项目、标签配置、复核、导出 |
| 数据资产 | A | 数据审计、manifest、split、锁定测试集、来源构成 |
| 模型与实验 | B | YOLO/PP-OCR 训练、评估、模型产物、进化账本 |

架构的关键是**快照、反馈、版本、部署四类状态不混写**：

- 预测快照保存“当时”的模型/部署/输入/输出，反馈只引用快照，不引用当前模型；
- 反馈先落 PostgreSQL，再由独立 worker 通过公开 API 创建 Label Studio 任务；
- 数据集版本、模型版本、部署版本分别由 A/B/C 发布，通过 ID 与哈希串联；
- 切换/回滚只改变 active 部署指针，不改历史模型与数据。

### 3.3 数据流与版本引用

一次完整迭代的数据流：

1. 用户上传图片，在线服务调用当前 active 模型推理；
2. 原图按内容寻址写入 MinIO，预测输出写为不可变快照（`snapshot_id`）；
3. 用户提交反馈（`snapshot_id`、错误类型、可选改正文本）；
4. 反馈按 `dedup_key` 合并，计算优先级，写入 PostgreSQL；
5. 独立 worker 用 `FOR UPDATE SKIP LOCKED` 领取待处理反馈，调用 Label Studio 公开 API 创建任务，写回 `ls_task_id`，状态 `pending → syncing → converted`；
6. A 在 Label Studio 复核/标注，导出 YOLO 与 OCR 可训练格式，发布不可变 manifest；
7. B 基于 manifest 训练，注册模型版本（`dataset_id + config_hash + git_commit + weights_sha256`）；
8. C 执行准入校验（只读验证集），切换 active，失败可回滚；
9. 新一轮预测继续写入快照，形成闭环。

版本引用链：

```text
prediction_snapshot.deployment_id -> deployments.model_id
feedback.snapshot_id -> prediction_snapshots
model_versions.dataset_id -> dataset_versions
model_versions.config_hash + git_commit + weights_sha256 -> 重放评估
```

### 3.4 数据契约

契约 v0.3 定义了 7 个核心对象：Sample、Annotation、DatasetVersion、ModelVersion、PredictionSnapshot、Feedback、ReannotationTask，以及 Deployment/DeploymentEvent/AdmissionReport/AdmissionPolicy 等支撑对象。核心设计：

- **坐标唯一真源**：原图像素 xyxy，导出 YOLO 时再归一化；
- **组件级模型规格**：ModelVersion 恰好包含一个 detector 和一个 recognizer；每个组件独立记录 CHW `input_shape`（`[3,640,640]` / `[3,48,320]`）、`color_space`/`color_conversion`/`pad_stage`、preprocess/postprocess、`framework`、`artifact_format`、`runtime`，避免用一个全局 `input_size` 混写 YOLO 与 OCR；
- **三元组可复现**：`dataset_id + config_hash + git_commit`，并记录权重 SHA256、评估脚本 commit、环境锁；
- **反馈二分**：`is_correct=true` 持久化为 `confirmed` 且不建回流任务；有误反馈才进入 Label Studio；
- **准入策略版本化**：AdmissionPolicy 有 `draft/active/retired`；`active` 时才允许切换，阈值由 B 提供，代码不硬编码；
- **准入报告绑定**：AdmissionReport 绑定 `model_id`、`dataset_id`、`component_weights`，`eval_split=val`、`sample_count>=1`；`registered` 必须有 passed 准入；
- **锁定测试集隔离**：`ValMetrics.eval_split=val`，`TestMetrics.eval_split=locked_test`；契约测试明确拒绝把 `locked_test` 用于准入；
- **manifest 拆分**：已标注 train/val/locked_test 一个 manifest（强制 `group_id`/`image_uri`/`annotation_uri`），候选池单独 manifest，物理上防止候选池污染训练/准入；
- **契约机器化**：`scripts/generate_contracts.py` 从单一来源生成 14 个 JSON Schema、14 个示例和 OpenAPI draft；**162 个测试（55 契约 + 107 API/单测）**覆盖枚举、坐标、必填、组件、正确反馈、准入策略、旧 payload 迁移、manifest 泄漏、per-model 目录与 fail-closed 路径。
- **旧数据可迁移**：Alembic `0002` 数据迁移为 v0.3 之前持久化的 model payload 补 `pad_stage`（detector→`pixel_domain`、recognizer→`normalized_tensor`），避免升级后 `/predict` 因旧对象校验失败而 500；迁移在本地 Compose 实测可重复执行且可 downgrade/upgrade 往返。
- **平台 ID 与标注哈希交接**：`review_id` 仅作追溯，正式 `sample_id`/`annotation_id` 由 A 首次发布时一次性生成并冻结 mapping，C 校验格式、唯一性与跨版本稳定；`validate_manifest.py --annotations-dir` 按 `sample_id + boxes + ocr + label_config_version` 重算 `annotation_sha256`，可在上传前离线发现缺失或篡改。

数据契约的详细字段见 `docs/contracts/data_contract_v1.md`，实现与测试见 `contracts/` 与 `tests/contract/`。

### 3.5 异常反馈与回流链路

反馈链路是 20%“在线服务与反馈回流”的核心：

1. 预测时写快照（原图哈希 + raw_output + parsed_output + model/deployment）；
2. 用户提交反馈，服务校验快照存在且不可变；`is_correct=true` 直接落库为 `confirmed`（`error_types=[]`、`priority=0`），不进入回流队列，也不创建 Label Studio 任务；
3. 有误反馈至少一个 `error_type`，计算 `dedup_key = sha256(v1|image_sha256|deployment_id|model_id|sorted(error_types)|normalized_corrected_text)`；
4. 同一 dedup 重复上报只增加 `report_count` 与优先级，不重复建任务；
5. `Idempotency-Key` 负责**请求级重试**：同 key 同 payload 返回原反馈，同 key 不同 payload 返回 409；dedup_key 负责**跨用户聚合**；
6. 新反馈 status=pending；独立 worker 领取，生成带短时签名 token 的原图 URL，调用 Label Studio 公开 API 创建任务（`external_id=feedback_id`）；
7. 成功写回 `ls_task_id`、`status=converted`、rtask `synced`；失败指数退避，5 次后 `rejected`；
8. `/feedback/stats` 按状态、错误类型、优先级聚合，前端/演示可展示待处理量。

当前实现：反馈、去重、优先级、幂等冲突、worker、签名媒体、Label Studio 任务创建均已实测（`docs/evidence/IT-06`、`IT-07`、`IT-11`）；正确反馈已持久化为 `confirmed` 且不建任务（`IT-16`）；Gradio 与一键 E2E 已覆盖正确/有误两条路径（`IT-17`）；真实 native 模型的 predict → 反馈 → worker converted → stats 闭环已通过（`IT-30`）。

### 3.6 模型准入、切换与回滚

准入只读验证集。切换前校验：

- 加载 `configs/admission_policy.json`，策略必须 `status=active` 且阈值完整；默认 `draft` 时返回 `ADMISSION_POLICY_UNCONFIGURED`；
- 请求的 `admission_policy_version` 与策略一致；
- 模型存在且为 candidate/registered；
- `val_metrics` 有非零 sample_count，detection mAP50 与 OCR exact/cer 非空，且达到策略阈值；
- 提供 `admission_report_uri` 与 `admission_policy_version`；
- 报告 `decision=passed`、`eval_split=val`、`sample_count>=1`、`model_id/dataset_id/component_weights` 与注册记录一致；
- 产物对象存在且 SHA256 匹配。

切换采用“不可变模型对象 + 锁内原子替换 active 引用”：在途请求继续持有旧模型，切换不中断；数据库只维护一个 active 部署。回滚读取 `previous_deployment_id`，校验产物后原子替换，并追加 `deployment_events` 审计。锁定测试集不参与任何准入判断。

早期用 dummy 权重/准入报告验证过 switch/rollback（`IT-07`）；V0 在真实权重上完成准入、注册与切换/回滚（`IT-28`）。V1 阶段进一步完成：per-model 受控目录与缓存重验（`IT-44`、`IT-50`）、V1 正式冻结（`IT-53`）、条件式本地注册与真实 admission evaluator（`IT-57`）、与 **V0→V1→V0 实机 switch/rollback**（API+DB+native+UI，`IT-58`；B 确认 `SWITCH_E2E=PASS`）。V1 val：E2E 169/191、整图 143/177；mAP50 0.98772；OCR GT-crop 183/191、CER 0.004343。**默认 admission policy 仍 draft，外部生产未授权；轻量化未做**。

### 3.7 存储、迁移与可复现

- PostgreSQL 存元数据：`objects`（JSONB 契约对象）、`feedback_index`（dedup/status/priority/next_retry_at）、`idempotency`、`system_state`（active_deployment_id、worker heartbeat）；
- MinIO 存原图、raw_output、manifest、模型产物；内容寻址 + SHA256；
- Alembic `0001_initial` 管理 schema，`0002_model_pad_stage` 做旧 payload 数据迁移，`migrate` 一次性服务在 API/worker 前执行；
- worker 独立容器，`FOR UPDATE SKIP LOCKED` 领取；heartbeat 写入 system_state，readiness 读取；
- 快照/数据集/模型对象不可覆盖；代码、配置、manifest、权重通过哈希与 Git commit 关联；
- **回归与冒烟**：GitHub Actions 在 Python 3.12 上运行契约测试、API 测试与 manifest 示例校验；`scripts/e2e_smoke.py` 一条命令串起 readiness → predict → 正确反馈 → 有误反馈 → worker converted → 统计 → 准入策略 → draft 切换拒绝，并把证据写入 `docs/evidence/IT-17/`，任一步失败即非零退出。

### 3.8 部署与安全

本机 Docker Compose：PostgreSQL、MinIO、Label Studio、API、独立 worker；镜像按 digest 固定（LS 1.23.2、MinIO RELEASE.2025-09-07、Postgres 16-alpine）；敏感配置在 `deploy/.env`，不提交 Git；API 分内部 token 与 admin token，PG/MinIO 不暴露公网端口；媒体 URL 使用短时签名 token。

### 3.9 关键设计取舍

| 决策 | 采用 | 替代 | 理由 |
| --- | --- | --- | --- |
| 预测快照 | 反馈前完整留存 | 只存 model+输入哈希，事后重跑 | 模型切换后无法还原当时预测 |
| 存储 | PG JSONB + 索引 + MinIO | 全量专用表/SQLite | 先保持契约对象、快速落地；迁移已可版本化 |
| 反馈回流 | 独立 worker + 重试 + SKIP LOCKED | 请求内同步调 LS | LS 波动不丢反馈；可扩展 worker |
| 去重 | 确定性 dedup_key + 报告计数 | 模糊相似度 | 可审计、可复现 |
| 幂等 | Idempotency-Key（payload hash） | 只靠 dedup | 请求重试与跨用户聚合职责分离 |
| 模型切换 | 不可变对象 + 原子引用 | 重启/改路径 | 无中断、可回滚 |
| V0 推理 | 原生 YOLO/PP-OCR | 先做 ONNX | B 确认原生权重；ONNX 后置 |
| 前端 | Gradio UI（基础版） | 只提供 API | 课程要求前端；已实现上传/框/OCR/反馈/统计/部署管理 |

---

## 5. 在线服务与反馈回流

### 5.1 服务能力与接口

已实现 FastAPI 服务，接口前缀 `/api/v1`，统一错误模型 `{code,message,details,request_id}`：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/health`、`/health/ready` | 存活/就绪（DB/MinIO/LS/model/worker） |
| POST | `/predict` | 上传图片或 sample_id，写快照，返回检测/OCR/日期 |
| GET | `/predictions/{id}` | 读取快照 |
| POST | `/feedback` | 反馈去重/幂等/优先级 |
| POST | `/feedback/{id}/sync` | 手动触发回流 |
| GET | `/feedback/{id}`、`/feedback/stats` | 状态/统计 |
| POST | `/datasets/publish` | 发布不可变数据版本 |
| POST | `/models` | 注册模型，校验权重对象/SHA256 |
| POST | `/deployments/switch`、`/rollback` | 准入/切换/回滚 |
| GET | `/deployments`、`/audit` | 部署/审计 |
| GET | `/admission/policy` | 读取当前准入策略（admin） |
| GET | `/media/{token}` | 签名媒体流 |

内部 token 与 admin token 分离；OpenAPI 由 FastAPI 自动生成（`/docs`）。`INFERENCE_BACKEND=native` 时 `/predict` 调用真实 NativeAdapter，`simulated=false`；默认 Docker API 仍为 Mock。测试：31 个 API 测试覆盖 predict、feedback 去重、幂等冲突、正确反馈、模型双组件、准入策略拒绝、旧 payload 迁移、媒体签名、worker 成功/失败；另有 38 个适配器/manifest/annotation 单测，其中包含真实 pipeline 映射与 fail-closed 路径。

### 5.2 前端与交互

Gradio UI 已实现完整反馈与部署管理；另有一个指向 native API 的实例（7861）用于真实模型演示：

- 上传图片、调用 `/predict`、显示检测框与 OCR/归一化日期/snapshot_id；
- 正确/有误标记、13 类错误多选、可选改正文本与备注；
- 提交反馈后显示 feedback_id/status/report_count/priority，并刷新统计；“正确”反馈落库为 `confirmed`，界面明确提示不会创建 Label Studio 任务；
- 统计含 pending/syncing/converted/confirmed/failed/rejected 与按错误类型计数；
- 部署管理页：准入策略（版本、状态、阈值）、模型/部署列表、切换（需 admission report + policy）与回滚按钮；非 `active` 策略会被前端提示且后端拒绝。

截图证据：`docs/evidence/IT-17/`（Mock 版反馈/统计/策略）、`docs/evidence/IT-29/ui-native-real.png`（真实模型识别）、`docs/evidence/IT-28/ui-deployment-real.png`（真实模型 active + active policy）。

限制（必须如实说明）：

- Docker API（7860）默认仍是 Mock（`simulated=true`），框中文字来自固定 Mock 输出；
- 真实模型通过 `INFERENCE_BACKEND=native` 提供（本机 conda API 8090 + Gradio 7861），Docker API 镜像未内置 YOLO/Paddle，演示前需按 runbook 0.1 启动 native 运行时；
- UI 顶部/结果区已按 `simulated` 动态显示，不再固定写 Mock；
- UI 管理操作使用服务端 env token，本地演示可用，生产需加登录/权限；
- 模型轻量化尚未完成；真实 val/E2E 指标已具备。

### 5.3 反馈去重与优先级

首个反馈 priority = base_severity + log2(1+report_count)。重复上报增加 report_count 并提升优先级；同 dedup 不重复建 LS 任务。`Idempotency-Key` 与 dedup 的职责已在契约和测试中明确。

### 5.4 Label Studio 回流

Label Studio 1.23.2，公开 REST API；实测 `Authorization: Token`、组织 legacy token、项目/任务/预标注创建、task id 读回。worker 生成签名媒体 URL，任务 `external_id=feedback_id`；实测 feedback → converted → LS task 8 → media 200。

### 5.5 模型切换与回滚

已实现准入校验、原子切换、回滚与审计；用 dummy 权重/报告验证流程。正式模型待 B 交付后重复同一流程，报告将使用真实 val 指标。

2026-11-22 已完成 V0 正式数据集的 Gate 2 验收：7,289 个对象逐字节 GET + SHA-256、1,767 行 manifest、177 条 locked_test 严格校验全部通过，0 错误；1,767 条 annotation 核心哈希与 1,767 条图像哈希均一致。按私密交接要求，dataset_id/URI/完整哈希不写入仓库。Gate 2 只代表数据发布验收，B 的训练 Gate 1、真实模型准入与部署仍独立执行。

随后 C 用真实 native pipeline 对 177 张 val 全量复评，独立得到 191 GT / 203 预测 / 186 匹配 / 164 raw-text 完全匹配 / 140 整图全对，所有比率与 B 报告逐项一致；CPU p50 347.44 ms、p95 664.03 ms。B 确认真实 OCR GT-crop val CER 为 0.004343。C 在本地测试配置 `configs/admission_policy.v0-local.json` 中激活 `admission-v1`（mAP50≥0.95、OCR exact≥0.93、CER≤0.01、p95≤800 ms、体积≤200 MiB），并完成真实 ModelVersion 注册、switch → rollback → switch 与 3 条审计；**这些是 C 侧本地测试结果，B 尚未正式批准 active/registered 或生产部署**，仓库默认 `configs/admission_policy.json` 保持 draft。API 已支持 `INFERENCE_BACKEND=native`：本机 conda 运行时下 `/predict` 返回 `simulated=false` 的真实结果（暖请求约 537 ms）；Docker API 默认仍为 Mock，演示前需切换到 native 运行时或构建带 YOLO/Paddle 的镜像，报告不得把默认 Docker Mock 表述为真实推理。

### 5.6 模型轻量化（真实 V0 已有，轻量化未做）

真实 V0（YOLOv8n + PP-OCRv5_mobile_rec）已交付并完成 val/E2E；轻量化仍计划做 ONNX Runtime/INT8 对比（体积、p50/p95、验证集精度）。当前 **没有轻量化前后对照数字**，报告不会用估算值填充。

### 5.7 当前局限

- Docker API 默认仍是 Mock；真实模型需 `INFERENCE_BACKEND=native` + 本机 conda 运行时，Docker 镜像尚未内置 YOLO/Paddle；
- UI 生产级认证未做；
- 轻量化未做，ONNX/INT8 对照待补；
- 正式指标已有 C-side val/E2E 与 B 报告，但最终报告/答辩口径仍需统一；
- V0 数据已冻结并通过 Gate 2，契约 v1 尚未正式冻结；
- worker 崩溃后 syncing 恢复、PG 集成测试、worker healthcheck 仍需补；CI 已多次通过（最新 `59bc806`，runs 45019462290/45019458332）。

---

## 6. 讨论

1. **闭环优先于模型分数**：在数据/模型未冻结时，先把快照、反馈、回流、版本、部署和审计做通，保证现场演示能力；Mock 明确标记，不冒充真实结果。
2. **公平性**：主动选样与随机补样必须同预算、同初始值、同评估协议；锁定测试集只做最终评估。
3. **可追溯**：快照、反馈、数据集、模型、部署、审计六类记录通过 ID/哈希串联；任一历史模型可按三元组重放。
4. **安全**：镜像固定、凭据不入库、PG/MinIO 不对外、媒体短时签名；轮换媒体 secret 会使旧任务 URL 失效，需重新签名。
5. **外部依赖**：A 的数据/manifest 是 v1 冻结和 B 训练的前置；B 的组件字段/权重/native adapter 是在线服务真实化的前置。

---

## 附录 A：C 侧证据索引

| 证据 | 内容 |
| --- | --- |
| `docs/evidence/IT-03/` | Compose 基线、四服务健康 |
| `docs/evidence/IT-04/` | C-01 API、predict/feedback/stats |
| `docs/evidence/IT-05/` | Label Studio 鉴权/任务/预标注 |
| `docs/evidence/IT-06/` | G1 签名媒体 + worker |
| `docs/evidence/IT-07/` | 准入/幂等/产物校验修订 |
| `docs/evidence/IT-08/` | PostgreSQL 持久化 |
| `docs/evidence/IT-10/` | 镜像固定 + 凭据轮换 |
| `docs/evidence/IT-11/` | Alembic + 独立 worker |
| `docs/evidence/IT-13/` | Gradio 基础版截图与 UI 函数 |
| `docs/evidence/IT-14/` | 演示排练截图 |
| `docs/evidence/IT-16/` | 契约 v0.3、正确反馈、准入策略、Compose 实测 |
| `docs/evidence/IT-17/` | 旧 payload 迁移实测、一键 E2E、新 UI 截图 |
| `docs/evidence/IT-24/` | V0 正式数据 Gate 2：7,289 对象、1,767 行、0 错误 |
| `docs/evidence/IT-26/` | B candidate 归档/权重/E2E 报告独立验签 |
| `docs/evidence/IT-27/` | NativeAdapter 真实 load/predict、CPU p50/p95 |
| `docs/evidence/IT-28/` | C-side 177 图 val、admission active、真实模型注册/切换/回滚 |
| `docs/evidence/IT-29/` | API native `/predict` 与真实 Gradio 截图 |
| `docs/evidence/IT-30/` | 真实模型一键 E2E（反馈→worker→stats） |
| `docs/evidence/IT-36/` | V0 native 真机 + 权重绑定 + 503 + 无 Mock 回退 |
| `docs/evidence/IT-42/` | 日期解析扩展（DMY/两位年份）+ 146 tests |
| `docs/evidence/IT-46/` | V1 staging 兼容性对账 + 不注册 native smoke |
| `docs/evidence/IT-47/` | 双真实模型目录加载隔离 + 失败回归 |
| `docs/evidence/IT-48/` | V0 补签签收 + V1 严格 Gate 2 |
| `docs/evidence/IT-50/` | API per-model 解析/缓存/失败路径测试 |
| `docs/handoff/v1-active/C_freeze_verification_20261207.json` | V1 正式冻结 C 独立复核 |
| `docs/handoff/v1-active/C_local_registration_receipt_20261207.json` | 条件式本地注册 + 真实 admission evaluator |
| `docs/handoff/v1-active/C_switch_e2e_receipt_20261207.json` | V0→V1→V0 API+DB+native+UI 切换/回滚 |
| `docs/handoff/v1-active/C_feedback_loop_20261208.json` | API+UI→LS review/correct→DB rtask 反馈闭环 |

## 附录 B：AI 协作清单（C 侧）

| 模块 | 工具 | 生成方式 | 人工核验 | 结果 |
| --- | --- | --- | --- | --- |
| 契约/生成器 | Claude Code | 生成 schema/示例/测试 | 55 契约测试；B 评审 | 已实现 |
| API/worker | Claude Code | 生成路由/store/worker | 107 API/单测；Compose + native E2E | 已实现 |
| PG/Alembic | Claude Code | 生成 store/迁移 | 重启持久化；0001+0002 数据迁移 | 已实现 |
| 推理适配器 | Claude Code | 接入 B reference pipeline；per-model 目录 | 12 路径/缓存测试；真实 V0/V1 load | 已实现（CPU） |
| 准入/部署 | Claude Code | policy/报告/注册/切换 | 真实 evaluator；V0→V1→V0 API+DB+UI | 已实现（本机演示） |
| 数据共享 | Claude Code | HTTPS MinIO、A/B 权限、Gate 2 | 7,289 对象 + V1 36/36 | 已实现 |
| CI/冒烟 | Claude Code | workflow、E2E、真实 UI/反馈演示 | 162 测试；CI success | 已实现 |
| 报告/图示 | Claude Code | 基于证据整理 | 人工核对数字与状态 | 草稿 v0.5 |
