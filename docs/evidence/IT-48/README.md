# IT-48 A V0 补签版本签收 + V1 严格增量 Gate 2

- 日期：2026-12-04
- 输入：A 私密 `DateLoop_V0_A_supplemental_issuance_to_C_20261204.zip`
- 结论：**V0 补签版本 C 独立签收 PASS；V1 严格增量 Gate 2 PASS**

## 1. V0 补签版本

| 检查 | 结果 |
| --- | --- |
| ZIP SHA-256 与 A 单独回执 | 一致（`d94733ad0968…`） |
| 内部 `SHA256SUMS.txt` | **3/3 OK** |
| DatasetVersion SHA-256 | `37bace073cae…`，与 A 回执一致 |
| 契约校验（PR #19 head contracts） | PASS |
| `frozen` | **true** |
| dataset_id / manifest / lock / full inventory / counts | 与既有 V0 验收证据一致 |
| 性质 | A 补充签发；`historical_original=false`，语义变更仅 `frozen`；`created_at` 沿用历史 manifest 时间，`issued_at=2026-12-04T09:09:45Z` |

C 结论：接受为父版本绑定依据；**不把它描述为历史原始签发**。

## 2. V1 严格增量 Gate 2（新版 verifier）

- 父版本 SHA：`37bace073cae…`
- V1 草稿 SHA：`54d602f6031f…`
- 父 manifest / lock / inventory：与既有 V0/V1 验收一致
- 本地 36 个增量对象：PASS
- 远端 GET + SHA-256：**36/36**
- 精确 prefix 枚举：GET 前 **36/36**、GET 后 **36/36**，expected 36
- 父版 1,767 行保留；父对象读取 0；locked_test 对象读取 0
- `errors=[]`，状态 `remote_increment_pass`

范围：仅 V1 增量对象与父版本元数据；**不是 DatasetVersion 冻结、ModelVersion 注册、准入或切换**。

## 3. 回执

C 已生成私密签收包（V0 补签签收 + V1 严格 Gate2 回执），通过既有私密渠道交 A；GitHub 不贴完整哈希。

## 4. 边界

- V1 草稿仍 `frozen=false`；正式冻结由 A 办理。
- 未注册、未切 active、未改默认 admission policy、未读 locked_test 样本对象。
