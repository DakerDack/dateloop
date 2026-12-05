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
| 正式 V1 dataset_id | `<V1 ds_>` | PENDING A 冻结 | A |
| parent_dataset_id | `<V0 ds_>` | PENDING | A |
| DatasetVersion SHA-256（`frozen=true`） | `<...>` | PENDING | A |
| manifest SHA-256 | `<...>` | PENDING（草稿值 `9527649c…`，以冻结版为准） | A |
| child locked_test list SHA-256 | `<...>` | PENDING | A |
| counts | total 1775 / train 1421 / val 177 / locked 177 | PENDING 冻结确认 | A/C |
| `frozen` | 必须为 `true` | PENDING | A |

## 3. C 严格增量 Gate 2

| 字段 | 值 | 状态 | 负责人 |
| --- | --- | --- | --- |
| 报告 SHA-256 | 私密 `gate2_remote_report_v2_20261204.json` | READY | C |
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

## 5. ModelVersion 注册草稿（未提交）

| 字段 | 填写要求 | 状态 |
| --- | --- | --- |
| model_id | 正式 V1 注册时生成，不复用 staging ID | PENDING |
| dataset_id | 必须指向正式 `frozen=true` V1 `ds_` | PENDING |
| config_uri / config_hash | 与正式训练/部署配置一致 | PENDING |
| git_commit / eval_script_commit | 与训练/评估代码一致 | PENDING |
| components | detector/recognizer 的 weights_uri、SHA、runtime、pre/postprocess 版本 | PENDING |
| pipeline_version | 与 artifact manifest 一致 | PENDING |
| val_metrics | B 冻结 VAL 指标；不填未测量数字 | PENDING B |
| environment_lock_uri | 与 B/ C 环境锁一致 | PENDING |
| status | **批准前不得写 `registered`** | PENDING |

## 6. Admission 报告草稿（只读）

| 项 | 要求 | 状态 |
| --- | --- | --- |
| policy_version | 与正式 policy 一致；默认 `admission_policy.json` 仍 draft | PENDING |
| component_weights | 两组件 SHA 与 ModelVersion 一致 | PENDING |
| metrics | 只用冻结 VAL；locked_test 不参与准入 | PENDING |
| decision | 批准前不得写 `passed` | PENDING |
| 报告 URI/哈希 | 私密渠道；不贴 GitHub | PENDING |

## 7. 批准与动作门禁

| 门禁 | 状态 | 负责人 |
| --- | --- | --- |
| A 正式 V1 `frozen=true` | PENDING | A |
| B `training_binding` / lineage bridge PASS | PENDING | B |
| B 对注册资料的明确批准 | PENDING | B |
| C 注册 ModelVersion | 批准后才做 | C |
| C 双真实权重 switch/rollback | 批准后才做 | C |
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
