# V1 注册前交接清单（C → B）

> 2026-12-05 · 状态：模板/检查表，不是注册、准入或切换授权
> 原则：正式 V1 `frozen=true` + B lineage bridge PASS + B 明确批准之前，**不创建 ModelVersion、不改 active、不做 switch**。完整哈希/URI/样本明细只走私密渠道；本文只放字段、计数和 SHA 前缀。

## 1. 父版本（V0）

| 字段 | 值 | 状态 | 负责人 |
| --- | --- | --- | --- |
| dataset_id | `<V0 ds_>` | READY（C 已签收） | A/C |
| DatasetVersion SHA-256 | `37bace073cae…` | READY | A/C |
| 签发性质 | supplemental issuance；`historical_original=false`；`issued_at` 单独记录 | READY | A |
| manifest SHA-256 | `0c164ca989a7…` | READY | A/C |
| locked_test list SHA-256 | `0d1eb050b299…` | READY | A/C |
| full inventory SHA-256 | `a8e1b1081528…` | READY | A/C |
| counts | total 1767 / train 1413 / val 177 / locked 177 | READY | A/C |
| C V0 Gate 2 | 7,289/7,289 objects，0 errors | READY | C |

## 2. 正式 V1 数据集

| 字段 | 值 | 状态 | 负责人 |
| --- | --- | --- | --- |
| 正式 V1 dataset_id | `ds_01M85SK7S187B6B4PNNRJG722S` | READY | A |
| parent_dataset_id | `ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8` | READY | A |
| DatasetVersion SHA-256（`frozen=true`） | `876c5cfc5665…` | **READY（C-verified frozen PASS）** | A/C |
| manifest SHA-256 | `9527649c8c88…` | READY | A/C |
| child locked_test list SHA-256 | `4520f46983e5…` | READY | A/C |
| counts | total 1775 / train 1421 / val 177 / locked 177 | READY | A/C |
| `frozen` | **true** | READY | A |
| A 冻结 commit | `6dbc01f3bb` | READY | A |
| C 冻结复核 SHA-256 | `632acffd102d…`（`C_freeze_verification_20261207.json`） | READY | C |

## 3. C 严格增量 Gate 2

| 字段 | 值 | 状态 | 负责人 |
| --- | --- | --- | --- |
| 报告 SHA-256 | `75514e73596d…`（`docs/handoff/v1-active/C_strict_gate2_20261204.json`） | READY | C |
| 父版本 SHA 绑定 | `37bace073cae…` | READY | C |
| V1 草稿 SHA 绑定 | `54d602f6031f…` | READY | C |
| 远端对象 GET + SHA | 36/36 | READY | C |
| prefix 枚举（GET 前/后） | 36/36 / 36/36 | READY | C |
| 父对象 / locked_test 读取 | 0 / 0 | READY | C |
| `errors` | `[]` | READY | C |
| 范围 | 仅增量 + 父元数据；不等于冻结/注册/准入 | READY | C |

## 4. 模型与权重

| 字段 | 值 | 状态 | 负责人 |
| --- | --- | --- | --- |
| V0 model_id | `mdl_01M81ACH39…` | READY | C |
| V0 detector / recognizer SHA 前缀 | `40bf77563a81…` / `031f6e22d7ba…` | READY | C |
| V1 staging model_id | `mdl_01M85K6BEZ…` | READY（staging，不可注册） | B/C |
| V1 detector / recognizer SHA 前缀 | `d2251653d5b1…` / `7b84aecb0065…` | READY | B/C |
| 派生映射审计 | `C_DERIVATION.json`、`staging_model.json`；原包 SHA 不冒充原始交付 SHA | READY | C |
| 本机双目录加载 | V0/V1 独立加载、无串模型、失败 fail-closed | READY（IT-47） | C |

## 5. ModelVersion 注册（B 条件式本机批准后已完成）

草稿文件：`docs/handoff/v1-active/C_model_version_draft_20261207.json`
注册 payload：`docs/handoff/v1-active/C_model_version_registered_20261207.json`

| 字段 | 值 | 状态 |
| --- | --- | --- |
| model_id（拟） | `mdl_08DDEGSSG1A…`（新 ID；不复用 staging ID） | DRAFT |
| dataset_id | `ds_01M85SK7S187B6B4PNNRJG722S`（frozen） | READY |
| config_uri / config_hash | 已发布对象 / `da5c5f102259…`（C 派生 config） | READY（R1） |
| git_commit / eval_script_commit | `eb5785f7192f…`（B 训练 metadata） | READY |
| components | detector `d2251653d5b1…` / recognizer `7b84aecb0065…`；runtime、pre/postprocess 按 B pipeline | READY |
| pipeline_version | `b-raw-date-pipeline-v0.1` | READY |
| val_metrics | 仅冻结 VAL 区域级 E2E `169/191`，口径已注明 | READY |
| latency_ms / size_bytes | p50 574.7 / p95 612.3 ms（CPU, batch1, warmup5, runs30）；140,500,937 bytes | READY（R2） |
| environment_lock_uri | 已发布对象；lock SHA `5d9d45dc…` | READY（R1） |
| status | **`registered`**（B 条件式本机非 active 注册批准） | DONE |
| admission | `decision=passed`、policy `admission-v1-candidate-20261207` | DONE |
| schema 校验 | ModelVersion JSON Schema 0 errors | READY |
| 对象发布 | 11 objects PUT+HEAD+GET SHA；下载后真实 load/predict PASS | READY（R1） |
| 注册回执 | `C_local_registration_receipt_20261207.json`；GET/DB 均 registered | DONE |

## 6. Admission 报告草稿（只读）

草稿文件：`docs/handoff/v1-active/C_admission_draft_20261207.json`

| 项 | 值 | 状态 |
| --- | --- | --- |
| policy_version | `admission-v1-candidate-20261207`；默认 policy 仍 draft | CANDIDATE（R2） |
| policy 文件 | `configs/admission_policy.v1-candidate.json`，status=draft | CANDIDATE |
| component_weights | 两组件 SHA 与 ModelVersion 一致 | READY |
| metrics | B 冻结 VAL：mAP50 `0.98772`、OCR exact `183/191`、CER `0.004343`、E2E `169/191`；来源报告 SHA 已列 | DRAFT（待 B 复核） |
| p95 / size | 实测 p95 612.3 ms、140,500,937 bytes；阈值候选 800 ms / 200 MB | READY（R2） |
| decision | **`passed`**（仅本机课程演示；evaluator 实跑，默认 policy 仍 draft） | DONE |
| 报告 URI | 已发布 `admission_report_passed.json`（SHA `662ed1…`，3,159 bytes） | READY |
| 候选/演示 policy | candidate `d5ec9f…`；demo-active 副本 `configs/admission_policy.v1-demo-active.json` | DONE |
| 评估方式 | `validate_admission` + 全部阈值实测；无跳过项 | DONE |

## 7. 批准与动作门禁

| 门禁 | 状态 | 负责人 |
| --- | --- | --- |
| A 正式 V1 `frozen=true` | **DONE** | A |
| C 冻结复核 | **PASS**（`632acf…`） | C |
| B `training_binding` / lineage bridge PASS | **PASS**（`fa54b4…`） | B |
| R1 真实对象发布/可加载 | **PASS**（B: R1 TECHNICAL PASS）：11 objects，GET SHA + 下载 load/predict | C |
| R2 候选 policy + 运行时证据 | **PASS**（B: R2 TECHNICAL PASS，非正式 admission）：p95 612.3ms、size 140.5MB | C |
| 最终对象同步 | **PASS**：S3 admission HEAD/GET SHA = 当前草稿 `8a2afe…` | C |
| B 对注册草稿的逐字段审查 | **DRAFT PASS** | B |
| B 条件式本机注册批准 | **APPROVED（仅本机非 active）** | B |
| C 真实准入 evaluator | **PASS**：`validate_admission` 全部阈值通过 | C |
| C 注册 ModelVersion | **DONE（local non-active）**：GET/DB 均 registered | C |
| C 双真实权重 switch/rollback | **PASS（B 批准的本机演示范围）**：V0→V1→V0，API+DB+native+UI；最终 active V0 | C |
| G4 feedback 闭环 | **PASS**：API+UI 提交 → worker → LS task/annotation → DB rtask；未重训 | C |
| 默认 admission policy | **仍 draft，未激活** | C |
| locked_test 解封/最终测试 | 单独审批；本轮不做 | A/B/C |

## 8. 私密渠道字段

以下只走私密渠道，不进 GitHub：

- 完整 DatasetVersion / manifest / inventory / 报告 SHA；
- 对象 URI、样本 ID、逐样本路径；
- 权重文件与任何原始数据；
- admission 报告全文与内部阈值细节（阈值本身可按 B 要求脱敏）。

## 9. 冻结后 C 的最小回执

1. V1 `frozen=true` 的 DatasetVersion SHA 与 manifest/lock SHA；
2. 冻结前后 manifest/lock 不变的核对结果；
3. 严格 Gate 2 报告 SHA（父版本绑定 + 36/36 GET + prefix 前后 36/36）；
4. ModelVersion 草稿字段与组件 URI/私密映射；
5. 明确声明：未注册、未切 active、未读 locked_test。
