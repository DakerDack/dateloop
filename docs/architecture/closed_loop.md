# DateLoop 数据闭环架构设计（v0.2 草案）

> 状态：已按 B 2026-11-04 评审与 2026-11-06 确认修订（V0 原生权重、组件级规格、正确反馈、准入策略、manifest 拆分），待 A/B 再次确认；目标在 G0 末冻结为 v1。
> 负责人：C（在线系统、反馈回流、模型部署与系统集成）
> 评审：A（数据与标注）、B（模型与实验）
> 更新日期：2026-11-04
> 关联文档：`docs/contracts/data_contract_v1.md`、`contracts/openapi.json`（待生成）、`docs/iterations/`（迭代记录）

---

## 1. 目的与范围

本文给出 DateLoop 的数据闭环系统设计，覆盖：

- 闭环架构与各环节输入/输出；
- 服务与接口边界（Label Studio 只通过公开 REST API 交互）；
- 数据集版本、模型版本、部署版本之间的引用关系；
- 异常反馈从客户端到重标注队列的完整链路；
- 模型准入、流量切换与回滚路径；
- 关键设计的替代方案对比。

**核心场景**：商品包装上的生产日期/有效期区域检测、OCR 识别与结构化解析。批次码仅作为数据支持充分时的扩展项。

**本文不覆盖**：模型训练算法细节（B）、数据清洗与标注质量（A）、最终报告写作。

---

## 2. 设计原则

1. **单一仓库**：应用、服务、契约、实验配置、脚本放在同一 Git 仓库；数据与权重不入普通 Git。
2. **外部标注平台**：Label Studio 视为外部服务，只通过公开 REST API 或 ML Backend 协议读写，不直接改其数据库。
3. **不可变快照**：预测快照、数据集版本、模型产物一旦写入不可覆盖；用内容寻址 + SHA256 校验。
4. **契约先行**：先冻结数据对象与接口 schema，再实现；契约变更必须评审。
5. **锁定测试集隔离**：`locked_test` 只用于最终评估，不参与训练、调参、模型选择或准入。
6. **可复现三元组**：任一历史模型可由「数据集版本 + 训练配置 + 代码版本」重放；权重哈希与环境锁作为补充证据。
7. **反馈可靠**：反馈先落库、后异步回流；失败可重试；重复上报合并不丢失信号。
8. **本机优先演示**：本机 Docker 全栈为主；云端 2C2G 仅作备份/远程入口，避免资源不足导致演示失败。

---

## 3. 系统上下文

### 3.1 参与者与外部系统

| 参与者/系统 | 职责 | 与闭环的接口 |
| --- | --- | --- |
| 用户/标注员 | 上传图片、查看识别结果、提交错误反馈、标注 | 浏览器 → Gradio/FastAPI；标注 → Label Studio |
| C 在线系统 | 推理、快照、反馈、回流、部署、切换/回滚 | FastAPI、Worker、Gradio、部署管理 |
| A 数据与标注 | 数据审计、Label Studio 配置、标注、数据集版本发布 | Label Studio REST API、数据集发布 API |
| B 模型与实验 | 训练 YOLO/PaddleOCR、评估、模型产物交付 | 模型注册 API、模型产物存储 |
| Label Studio | 外部标注平台 | 公开 REST API / ML Backend |
| MinIO | 对象存储（原图、快照、manifest、模型产物） | S3 兼容 API |
| PostgreSQL | 元数据、状态机、审计 | 内部网络 |

### 3.2 信任边界

- 浏览器只信任 C 的 API/UI；不直接访问 PostgreSQL/MinIO。
- Label Studio 是外部服务；C 只通过 API 交互，不共享数据库。
- 模型权重和数据集通过 MinIO/对象存储交换；Git 只存代码、配置、manifest 指针与哈希。
- 管理端（切换/回滚）使用独立 admin token，不与普通预测/反馈 token 混用。

---

## 4. 闭环架构

```mermaid
flowchart LR
  U["用户 / 标注员"] -->|浏览器| WEB["Gradio 前端"]
  WEB --> API["FastAPI /api/v1"]
  API --> INF["推理适配器<br/>YOLOv8n + PP-OCRv5_mobile_rec<br/>V0 原生 / ONNX 后续"]
  INF --> MODEL["模型产物<br/>MinIO"]
  API --> SNAP["预测快照<br/>MinIO + PostgreSQL"]
  API --> FBSVC["反馈服务"]
  FBSVC --> DB["PostgreSQL<br/>元数据 / 状态机 / 审计"]
  FBSVC --> WK["回流 Worker"]
  WK -->|公开 REST API| LS["Label Studio<br/>外部服务"]
  LS --> A["成员 A<br/>标注 / 数据资产"]
  A -->|发布 manifest| DS["数据集版本<br/>不可变 manifest"]
  DS --> B["成员 B<br/>训练 / 评估"]
  B -->|注册模型| REG["模型注册<br/>三元组 + 指标"]
  REG --> GATE["准入校验<br/>仅验证集"]
  GATE --> DEP["部署管理<br/>active / candidate / rollback"]
  DEP --> INF
  DEP --> AUD["部署审计<br/>append-only"]
```

### 4.1 闭环的 10 个环节

1. 用户上传图片，C 调用当前 `active` 模型推理。
2. 推理结果与原图写入不可变预测快照；返回 `snapshot_id`。
3. 用户标记错误，提交 `feedback`（引用 `snapshot_id`，不是当前模型）。
4. 反馈先落 PostgreSQL；按 `dedup_key` 合并重复上报，计算优先级。
5. 回流 Worker 异步在 Label Studio 创建任务（带原图与预标注），记录 `ls_task_id`。
6. A 在 Label Studio 复核/标注，导出为 YOLO 与 OCR 可训练格式。
7. A 发布不可变数据集版本（manifest + 统计 + 来源构成 + 划分）。
8. B 基于数据集版本训练 YOLO/PaddleOCR，评估并注册模型版本。
9. C 做候选准入校验（只看验证集指标、延迟、体积、健康检查）。
10. C 原子切换 `active` 模型；失败或退化时可一键回滚；全过程写审计。

---

## 5. 数据流时序

```mermaid
sequenceDiagram
  autonumber
  participant U as 用户
  participant API as FastAPI
  participant INF as 推理适配器
  participant SNAP as 快照存储
  participant DB as PostgreSQL
  participant WK as 回流 Worker
  participant LS as Label Studio
  participant A as 成员 A
  participant B as 成员 B
  participant DEP as 部署管理

  U->>API: POST /api/v1/predict (image)
  API->>INF: infer(image)
  INF-->>API: detections + ocr + parsed_output
  API->>SNAP: 写原图 + raw_output（不可变）
  API->>DB: insert prediction_snapshot
  API-->>U: snapshot_id + result

  U->>API: POST /api/v1/feedback (snapshot_id, error_types)
  API->>DB: 校验快照；按 dedup_key upsert feedback
  API-->>U: feedback_id + status

  WK->>DB: 领取 pending/failed 且到期任务
  WK->>LS: 创建任务（external_id=feedback_id）
  LS-->>WK: task_id
  WK->>DB: feedback.status=converted；记录 rtask

  A->>LS: 复核/标注
  A->>API: 发布 dataset manifest
  API->>DB: insert dataset_version
  B->>API: 注册 model_version（dataset/config/commit）
  DEP->>DB: 准入校验（仅验证集）
  DEP->>INF: 原子切换 active 模型
  DEP->>DB: 写 deployment_event 审计
```

> 注：A/B 也可以通过脚本调用同一 API；图中以 API 表示统一入口。任何情况下都不允许直接改数据库或覆盖已发布版本。

---

## 6. 服务与接口边界

| 边界 | 负责方 | 实现/接口 | 不承担 |
| --- | --- | --- | --- |
| 在线 API | C | `apps/api`：FastAPI + Pydantic，OpenAPI | 训练、数据清洗 |
| 前端 | C | `apps/web`：Gradio，显示框/OCR/反馈/统计 | 直接访问数据库/对象存储 |
| 推理适配 | C | `services/inference`：V0 原生 Ultralytics/PaddleOCR，复用 B 的组件级 pre/post；ONNX 后置 | 重新实现 B 的预处理 |
| 反馈回流 | C | `services/feedback`：worker、去重、重试、LS 客户端 | Label Studio 内部业务逻辑 |
| 部署管理 | C | 模型加载、原子切换、回滚、审计 | 训练与评估 |
| 标注平台 | A | Label Studio 项目、标签配置、标注质量 | C 不直接写 LS 数据库 |
| 数据资产 | A | 数据集划分、manifest、锁定测试集 | C 不做大规模清洗 |
| 模型与实验 | B | 训练、评估、模型包、进化账本 | C 不训练模型 |
| 对象存储 | 基础设施 | MinIO，S3 兼容 | 不对外暴露管理端口 |

### 6.1 契约文件

- `docs/contracts/data_contract_v1.md`：7 个核心对象 + 枚举 + 不变量；
- `contracts/schemas/*.json`：JSON Schema（已生成，Draft 2020-12）；
- `contracts/openapi.json`：OpenAPI 3.1 draft（已生成；C-01 后由 FastAPI 重新导出）；
- `contracts/README.md`：契约版本与冻结记录。

---

## 7. 版本引用与可复现三元组

### 7.1 引用链

```text
prediction_snapshot.deployment_id ──> deployment.model_id
feedback.snapshot_id ──> prediction_snapshot
dataset_version.dataset_id ──> model_version.dataset_id
model_version.config_hash + git_commit + weights_sha256 ──> 可重放评估
```

### 7.2 模型版本必须记录

| 字段 | 作用 |
| --- | --- |
| `dataset_id` | 训练所用不可变数据集版本 |
| `config_uri` / `config_hash` | 训练配置与哈希 |
| `git_commit` | 训练/推理代码版本 |
| `components[].weights_sha256` | 检测/识别权重哈希 |
| `components[].input_shape` / `preprocess` / `postprocess` | **组件级**输入与前后处理规格（detector 与 recognizer 分开） |
| `components[].framework` / `artifact_format` / `runtime` | 训练框架、产物格式（pt/pdparams/onnx）、推理运行时 |
| `pipeline_version` | 管线版本；不能替代组件规格 |
| `val_metrics` | 准入依据（detection/ocr/e2e；只看 `eval_split=val`） |
| `admission` | 准入报告（policy_version、report_uri、decision、metrics） |
| `test_metrics` | 锁定测试集评估记录，不参与准入 |
| `eval_script_commit` / `environment_lock_uri` | 复现评估脚本与环境 |

### 7.3 重放流程

1. 检出 `git_commit`；
2. 按 `dataset_id` 拉取不可变 manifest 与样本；
3. 按 `config_uri` 还原训练配置，校验 `config_hash`；
4. 校验权重 `weights_sha256`；
5. 运行同一评估脚本，在 `locked_test` 上复算指标；
6. 对比记录值，输出重放报告并归档。

---

## 8. 异常反馈链路（架构评分必答）

### 8.1 完整链路

```text
识别
  → 写预测快照（原图 + raw_output + parsed_output + model/deployment）
  → 用户提交 feedback（带 Idempotency-Key）
  → 校验 snapshot 存在且不可变；校验 is_correct/error_types
      ├─ is_correct=true → status=confirmed、priority=0、error_types=[]，直接落库，不建 LS 任务
      └─ is_correct=false / 缺省 → 至少 1 个 error_type，进入回流
  → 计算 dedup_key
  → 已存在：report_count + 1，priority 上调，不重复建 LS 任务
  → 新反馈：status=pending，入队
  → Worker 领取（跳过 is_correct=true）：创建 LS 任务（原图 URL + 预标注 + external_id=feedback_id）
  → 成功：status=converted，记录 ls_task_id/rtask；失败：指数退避重试
  → /feedback/stats 按状态（含 confirmed）、错误类型、优先级聚合
```

### 8.2 原图与预测快照留存

- 原图按内容寻址写入 MinIO：`samples/sha256/<hash>.<ext>`。
- 快照 JSON 写入：`snapshots/<yyyy>/<mm>/<snapshot_id>/raw_output.json`。
- 快照记录当时的 `deployment_id`、`model_id`、`pipeline_version` 与管线级 pre/post 版本；组件级规格以 ModelVersion 的 Component 为准。
- 反馈只引用 `snapshot_id`；模型切换/回滚后仍能还原当时预测。
- 快照/原图不做覆盖写；清理只能按保留策略归档，不能改写。

### 8.3 去重键

```text
dedup_key = sha256(
  "v1|" +
  image_sha256 + "|" +
  deployment_id + "|" +
  model_id + "|" +
  ",".join(sorted(error_types)) + "|" +
  normalized_corrected_text
)
```

- `normalized_corrected_text`：Unicode NFKC、去首尾空白、压缩连续空白；空值用空串。
- `feedback.dedup_key` 建唯一索引；重复上报只增加 `report_count` 和优先级，不重复建任务。
- 同一 feedback 在 Label Studio 用 `external_id=feedback_id` 保证幂等；C 侧唯一索引是第二道保险。

### 8.4 优先级

```text
priority = base_severity(error_types)
         + log2(1 + report_count)
         + recency_bonus
```

- `base_severity` 可配置（例如：漏检/错字 3，框偏移/格式 2，图像质量 1，其他 0）。
- `recency_bonus` 可按时间衰减；具体权重在 `configs/feedback.yaml` 冻结。
- 优先级只影响待处理排序，不影响数据是否进入训练集；仍需 A 复核。

### 8.5 状态机

```mermaid
stateDiagram-v2
  [*] --> pending
  [*] --> confirmed: is_correct=true（不回流）
  pending --> syncing: worker 领取
  syncing --> converted: LS 任务创建成功
  syncing --> failed: LS API 失败
  failed --> syncing: 重试（指数退避）
  failed --> rejected: 超过最大重试/人工驳回
  pending --> rejected: 人工驳回
  converted --> [*]
  confirmed --> [*]
  rejected --> [*]
```

### 8.6 失败与重试

- Worker 每 2 秒轮询 `pending` / `failed` 且 `next_retry_at <= now()` 的记录。
- PostgreSQL 使用 `FOR UPDATE SKIP LOCKED` 领取，避免多 worker 重复处理。
- 最大重试次数、退避基数写在 `configs/feedback.yaml`；超过后置 `failed` 并告警。
- LS 不可用时反馈不丢失；演示时可展示 `pending → converted`。

### 8.7 隐私与脱敏

- 反馈只存伪匿名 `reporter_pseudo_id`，不存姓名/手机号/邮箱。
- 原图可能含敏感信息；演示只用合法样例；对外展示前打码。
- 对象存储与数据库不公开端口；图片通过带短时签名 token 的 API 流式读取。

---

## 9. 模型准入、切换与回滚

### 9.1 候选注册

B 通过 `POST /api/v1/models` 注册模型版本，状态 `candidate`；必须提供：

- `dataset_id`、`config_hash`、`git_commit`；
- **恰好两个组件**：detector + recognizer；每个组件携带 `input_shape`、preprocess/postprocess、`framework`、`artifact_format`、`runtime`、权重 URI + `weights_sha256`；
- V0 允许原生权重（YOLOv8n `pt` / PP-OCRv5_mobile_rec `pdparams`）；ONNX 不是前置条件；
- `val_metrics`（detection/ocr/e2e，`eval_split=val`）；
- 可选 `test_metrics`（只记录，不参与准入）；
- `admission`（正式切换前必须提供通过的报告）；
- `eval_script_commit`、`environment_lock_uri`。

### 9.2 准入校验（只读验证集）

| 校验项 | 规则 | 数据来源 |
| --- | --- | --- |
| 策略状态 | `AdmissionPolicy.status == active`，否则拒绝切换 | `configs/admission_policy.json` |
| 策略版本 | 请求 `admission_policy_version` 与加载策略一致 | 切换请求 |
| 阈值完整 | `min_sample_count` 与检测/OCR 阈值必须非空 | 准入策略 |
| 指标门槛 | `val_metrics.detection.mAP50`、`ocr.exact_match`、`ocr.cer` 达到配置阈值 | 验证集 |
| 样本数 | 准入报告 `metrics.sample_count >= policy.min_sample_count` | 验证集 |
| 准入报告 | `admission.decision=passed`；`admission.metrics.eval_split=val`；`policy_version` 有效 | 准入报告 |
| 延迟门槛 | `p95` 延迟 ≤ 策略上限（若配置） | C 的基准脚本 |
| 体积门槛 | `size_bytes` ≤ 策略上限（若配置） | 模型产物 |
| 产物完整性 | 每个组件权重存在，SHA256 匹配；报告中的 model/dataset/weights 与注册记录一致 | MinIO |
| 健康检查 | 固定 smoke 图可推理 | 推理服务 |
| 契约兼容 | 组件级 input/pre/post schema 版本一致 | OpenAPI/契约测试 |

错误码：`ADMISSION_POLICY_UNCONFIGURED`、`ADMISSION_POLICY_MISMATCH`、`ADMISSION_BELOW_THRESHOLD`、`ADMISSION_INVALID`、`MODEL_NOT_CANDIDATE`，统一映射为 HTTP 409。

**硬约束**：`locked_test` 指标不得用于准入、模型选择、超参调整或权重筛选。策略默认 `draft`，B 未提供真实 val 阈值前禁止切换。

### 9.3 切换

```text
POST /api/v1/deployments/switch
  → 校验候选模型 + admission report/policy（缺失或未通过直接拒绝）
  → 校验报告 eval_split=val、sample_count>=1、指标非空、哈希一致
  → 加载新模型到内存（不变对象）
  → 固定 smoke 图推理 + 健康检查
  → 锁内原子替换 active 引用
  → 写 deployments（status=active, previous_deployment_id=旧）
  → 写 deployment_events（append-only）
  → 旧模型标记 retired（不立即删除产物）
```

- 在途请求持有旧模型引用，切换不中断；请求完成后旧模型可安全释放。
- 数据库部分唯一索引保证同一时刻只有一个 `active`。
- 切换失败：不改变 active，写 `health_fail` / `admission_fail` 事件。

### 9.4 回滚

```text
POST /api/v1/deployments/rollback
  → 读取当前 active 的 previous_deployment_id
  → 校验目标模型产物与哈希
  → 原子替换 active 引用
  → 写 deployment_events（event_type=rollback）
  → 当前部署标记 rolled_back
```

- 回滚只切模型，不改数据；数据集版本与模型版本仍保留。
- 代码回滚与模型回滚分开：代码回滚通过 Git commit/镜像 tag，模型回滚通过 deployment 记录。
- 审计表 append-only，记录操作者、原因、时间、结果。

### 9.5 流量切换（报告讨论项）

- 演示环境固定 `traffic_ratio=100`；生产可讨论按比例分流（A/B 测试）。
- 替代方案：独立推理服务 + 蓝绿/金丝雀；课程规模用进程内原子引用切换，报告里对比差异。

---

## 10. 存储设计

### 10.1 PostgreSQL 表

| 表 | 关键字段/约束 |
| --- | --- |
| `samples` | `sample_id` PK、`image_sha256`、`split`、`group_id` |
| `annotations` | `annotation_id` PK、`sample_id` FK、`label_config_version` |
| `dataset_versions` | `dataset_id` PK、`parent_dataset_id`、`manifest_sha256`、`frozen` |
| `dataset_members` | `dataset_id + sample_id` 唯一、`split` |
| `model_versions` | `model_id` PK、`dataset_id`、`config_hash`、`git_commit`、`status` |
| `model_components` | `model_id + role` 唯一、`weights_sha256` |
| `prediction_snapshots` | `snapshot_id` PK、`deployment_id`、`model_id`、`image_sha256` |
| `feedback` | `feedback_id` PK、`snapshot_id` FK、`dedup_key` 唯一、`status`、`priority` |
| `reannotation_tasks` | `task_link_id` PK、`feedback_id` 唯一、`sync_status`、`next_retry_at` |
| `deployments` | `deployment_id` PK、`model_id`、`status`；部分唯一索引保证一个 `active` |
| `deployment_events` | append-only；`event_type`、`from_model_id`、`to_model_id`、`result` |
| `audit_log` | 通用审计：actor、action、object、request_id、时间 |

### 10.2 MinIO 桶

| 前缀 | 内容 | 不可变性 |
| --- | --- | --- |
| `samples/sha256/<hash>.<ext>` | 原图，内容寻址 | 不覆盖 |
| `snapshots/<yyyy>/<mm>/<snapshot_id>/` | `raw_output.json`、快照元数据 | 不覆盖 |
| `datasets/<dataset_id>/` | `manifest.json`、`stats.json` | 冻结后不覆盖 |
| `models/<model_id>/` | `config.json`、权重、`admission_report.json`、`eval_report.json` | 不覆盖 |
| `benchmarks/` | 延迟/体积对照结果 | 追加 |

### 10.3 保留与备份

- 快照/反馈在数据集发布前保留；发布后按保留策略归档，不删除原图哈希引用。
- 演示前执行 `pg_dump` + MinIO 数据目录备份；演示后冻结。
- 对象存储私有、开启版本化；只通过 Nginx/API 暴露必要路径。

---

## 11. 部署拓扑

### 11.1 本机全栈（演示主环境）

```text
Windows 11 + Docker Desktop (WSL2)
  ├─ label-studio      :8081（本机；A 可局域网访问）
  ├─ postgres          内部网络 only
  ├─ minio             内部网络 only
  ├─ dateloop-api      :8080（FastAPI + Gradio + inference + worker）
  └─ 数据卷/绑定       <DATA_DIR>（如 ./dateloop-data）
浏览器 → http://localhost:8080
```

- 现有本地 `muti_tagent` 项目（`xizhi:8000`、`mysql80`）保持不动；DateLoop 使用独立 project/network/端口。
- 外网演示如需 URL，用 Cloudflare Tunnel/ngrok；本地 `localhost` 本身已是 Web 服务。

### 11.2 云端备份（可选）

- 阿里云 2C2G：Nginx + 单进程 API/Gradio/inference + PG/MinIO，LS 外置；仅作备份/远程入口。
- 不把 LS 和推理同时放在 2C2G 上；资源预算见迭代记录/计划文件。
- 云端不删除现有服务，直到本机演示稳定并确认不需要。

### 11.3 安全

- 只暴露前端/API；PostgreSQL/MinIO 不映射公网。
- UI 登录 + API Bearer token；管理端独立 admin token。
- 上传限制大小/类型；图片解码防炸弹；路径不可穿越。
- `.env`、Token、权重、原始数据不入 Git；仓库公开前扫描。

---

## 12. 关键决策与替代方案

| 决策 | 采用 | 替代 | 理由 |
| --- | --- | --- | --- |
| 预测快照 | 反馈前完整留存（原图 + raw output） | 只存 model_id + 输入哈希，事后重跑 | 模型会切换，事后重跑无法还原当时输出；评分要求留存 |
| 存储 | PostgreSQL + MinIO | SQLite + 本地文件；纯文件系统 | 版本引用、审计、并发更稳；与报告架构一致 |
| 反馈回流 | 落库 + 异步 worker + 重试 | 请求内同步调 LS | LS 不可用时反馈不丢；可展示状态机 |
| 去重 | 确定性 dedup_key + 唯一索引 | 模糊相似度 / 不去重 | 可审计、可复现；合并重复上报 |
| 模型切换 | 不可变模型对象 + 锁内原子引用 | 重启进程 / 改路径 | 无中断、可立即回滚；在途请求不受影响 |
| 回流并发 | PG 轮询 + SKIP LOCKED | Celery/RabbitMQ | 课程规模够用、少一个组件 |
| 推理 | V0 原生 Ultralytics + PaddleOCR（组件级 pre/post） | 先做 ONNX | B 已确认 V0 原生权重；ONNX 需先完成逐样本一致性/延迟验证，后置 |
| 演示环境 | 本机全栈 | 阿里云 2C2G | 本机 32 GB RAM + 8 GB GPU；避免 OOM |
| 外网入口 | localhost，必要时 Tunnel | 公网 80/443 | 降低安全组/备案/网络风险 |

---

## 13. 风险与开放问题

| 风险/问题 | 影响 | 负责人 | 缓解 |
| --- | --- | --- | --- |
| 原生权重/依赖版本未锁定 | 推理环境不匹配 | B/C | 组件级 `framework/runtime/artifact_format` + 版本锁；ONNX 后置 |
| A 的 LS 本机访问方式/Token 未定 | G4 回流演示受阻 | A/C | 转交确认清单；本机 LS 优先 |
| 锁定测试集泄漏 | 评估失效 | A/B/C | `datasets/publish` 校验 split/group_id；A 做近重复 |
| 契约频繁变更 | 返工 | A/B/C | G0 末冻结 v1；破坏性变更走 v2 |
| 2C2G 云端资源不足 | 备份不可用 | C | 仅 lite profile；必要时升配 |
| 本机 Docker/WSL2 故障 | 演示中断 | C | 演示前重启验证；云备份/录屏 |
| 隐私/敏感信息 | 合规风险 | C/A | 脱敏、合法样例、私有存储 |
| 反馈优先级权重未定 | 选样偏差 | B/C | `configs/feedback.yaml` 冻结；A/B 评审 |

---

## 14. G0 验收清单

- [ ] A/B 评审本文与 `data_contract_v1.md`；
- [ ] 7 个核心对象字段与枚举冻结；
- [ ] Component 级输入/pre/post、framework/artifact_format/runtime 冻结；
- [ ] AdmissionReport/policy 字段与切换准入门槛冻结；
- [ ] `locked_test` 划分与哈希由 A 冻结；
- [ ] B 确认组件级原生权重、输入形状与前后处理规格；ONNX 后置；
- [ ] A 确认 LS 项目/标签配置/Token/测试样例；
- [ ] 生成 JSON Schema 与 `contracts/openapi.json`；
- [ ] 契约测试通过（序列化、非法值、坐标边界、版本字段）；
- [ ] 本机 Compose 空壳 `/health` 通过；
- [ ] C-03 Label Studio API 鉴权/任务导入跑通。

---

## 15. 术语

| 术语 | 含义 |
| --- | --- |
| 闭环 | 识别 → 反馈 → 回流 → 标注 → 数据版本 → 训练 → 模型 → 部署 → 识别 |
| 预测快照 | 某次推理的不可变输入/输出记录，feedback 引用它 |
| 候选池 | 可被主动选样/随机补样选入训练的数据集合 |
| 锁定测试集 | 只用于最终评估，不参与训练/调参/准入 |
| 三元组 | dataset_id + 训练配置 + git commit |
| 准入 | 候选模型进入 active 前的指标/延迟/体积/健康检查 |
| 回流 | 用户反馈进入 Label Studio 重标注队列的过程 |
