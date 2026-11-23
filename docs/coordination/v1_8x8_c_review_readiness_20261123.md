# V1 8+8 C 侧独立复核 readiness（2026-11-23）

依据：[B 分工文档](https://github.com/DakerDack/dateloop/blob/feat/b-loader-smoke-preflight/docs/coordination/v1_8x8_annotation_responsibilities_20261123.md)（commit `45d9561`）、A 的 `docs/v1-annotation-intake.md`、`docs/v0-date-label-review.md`，以及 `scripts/package_v1_reviewed_annotations.py` 的实际字段/校验逻辑。本文只描述复核准备，不代表标注、冻结或训练已开始。

## 1. 复核人与可参与时间

- **复核人**：C 侧真人用户（GitHub 账号 `@Mikeys5s` 背后的实际操作者），与 A 的初次标注员为不同的人。GitHub 只公开该非敏感别名；Label Studio 数字账号/联系方式仅在授权私密渠道确认。
- **冻结记录字段**：A 的 `formal_pool_frozen` 记录中 `A_independent_reviewer` 使用 `Mikeys5s`（已确认）。打包脚本按 `casefold()` 完全匹配复核 CSV 的 `reviewer`，拼写必须一致。
- **可参与时间**：即刻可开始，无排期阻塞。具体每日时段由用户本人在私密渠道与 A/B 对齐，不在 GitHub 公布个人日程。
- **独立性声明**：复核人未参与 A 的初次标注，未提前查看 active/random 臂分配；不复核自己产出的内容。

## 2. 最小输入（A 在 B 正式选样后私密提供）

1. 匿名混排的 16 个 Label Studio 任务（`v1-001` 起），任务内不含臂、模型预测或真值。
2. Label Studio 完整导出 JSON（含 `completed_by`、首次有效 `annotation`、`result` 日期框）。
3. 原图与 `ocr_crops/`（由 A 的 `prepare-review` 生成），以及该步骤生成的 `box_review.csv`、`ocr_review.csv`、`effort.csv` 空表。
4. A 的 `intake_receipt.json`、`tasks.json`、`pool freeze` 记录与非敏感 SHA 清单。
5. 两臂分配文件（`assignments_private.csv`）由协调人保管；C 在复核结论定稿前不打开、不引用。

## 3. 逐图复核规则

对 16 张图逐一核对，规则与 A 的 `docs/v0-date-label-review.md` 一致：

### 日期框（box）
- **漏标**：包装上每处清晰可辨的生产日期/有效期都必须有框；同一日期重复印刷且清晰时逐处框选；生产日期与有效期分别画框。
- **误框**：`EXP`、`MFG` 等说明词、批次/产线代码、相邻时分秒不得入框；日期与时刻之间用点号分隔时，右边界止于最后一个日期字符之后、分隔点之前。
- **边界**：框必须覆盖日期全部笔画和内部符号；不得裁掉字符，也不得包含相邻非日期字符。
- **重复/重叠**：同一实例不得重复框；框与框不得指向同一日期实例的不同版本。
- **原图核对**：以原图为准，不以模型预测或 A 的说明代替判断；图片 EXIF 旋转必须已解析（A 脚本会拒绝未解析图片）。

### OCR 原文（ocr）
- 严格按框内可见原文录入：保留空格、大小写、日期内部分隔符；不补年份、不做日期归一化、不改写。
- 逐字符核对错字、漏字、多字；框太小导致字符被裁掉时先退回改框，再重新裁剪复核。
- 空文本、制表符、换行不允许进入最终 accepted 行。
- 字符/文字系统超出已冻结字典范围时，登记 `out_of_scope` 与理由，不擅自改写原文。

### 裁剪（crop）
- `crop_path`、`crop_bounds`、`crop_sha256` 必须与实际框和原图一致；改框后必须重新生成裁剪，不能沿用旧裁剪。
- 裁剪图必须完整包含框内日期，无黑边/错位/旋转。

### 判定与状态
- `review_status` 只使用：
  - `accepted`：该图/该框/该区域全部通过；
  - `rework`：存在明确缺陷，退回 A 修正。
- 返工原因优先使用契约 13 个 `error_type`：`missed_date_region`、`false_positive_region`、`box_offset`、`wrong_character`、`missing_character`、`extra_character`、`format_parse_error`、`blur`、`glare`、`tilt`、`occlusion`、`low_resolution`、`other`；`other` 必须写具体说明。
- **时间顺序**：`reviewed_at` 必须是带时区的 ISO 8601 时间，且不早于对应 annotation 的 `created_at`；`reviewer` 必须与冻结记录中的名字完全一致。
- **改框后的血缘**：一旦 A 改框并重新导出，`annotation_id`/`result_sha256` 会变化，必须重新生成 review 目录并重做该图复核；不得在旧 `box_review.csv` 上直接改结果。

## 4. 工时记录（`effort.csv`）

字段：`review_id, initial_box_sec, initial_ocr_sec, qa_sec, rework_sec, timing_source, timing_note`

- `initial_box_sec` / `initial_ocr_sec`：A 初次标注实际用时，C 不改动。
- `qa_sec`：C 实际逐图复核秒数（含看原图、核框、核裁剪、核原文）。
- `rework_sec`：A 按返工意见实际修正用时，由 A/协调人填写。
- 非空秒数必须为有限非负数，且 `timing_source` 写明来源（如 `manual_stopwatch`、`label_studio_timestamps`）。
- 确实无对应活动可填 0；无法计时则留空，并在 `timing_note` 写明原因。
- 多轮复核的 `qa_sec` 采用**累计实际秒数**，每轮拆分写入 `timing_note`（此口径需 A/B 确认后执行）。

## 5. 输出与回执

私密复核目录（不提交 Git）：

```text
review/
  box_review.csv
  ocr_review.csv
  effort.csv
  rework_list.csv          # review_id, annotation_region_id, error_type, detail
  review_receipt.md        # 脱敏汇总
  ocr_crops/               # 由 A 生成，复核只读
```

- `box_review.csv` 表头：`review_id,annotation_id,result_sha256,review_status,reviewer,reviewed_at`
- `ocr_review.csv` 表头：`annotation_id,annotation_region_id,confirmed_transcription,crop_bounds,crop_path,crop_sha256,review_id,review_status,reviewer,reviewed_at`
- `effort.csv` 表头：`review_id,initial_box_sec,initial_ocr_sec,qa_sec,rework_sec,timing_source,timing_note`
- 最终交给 A 打包前，所有框与 OCR 行必须为 `accepted`，覆盖必须与任务/区域集合完全一致，不能多行、少行或改 `annotation_id`/`result_sha256`。

`review_receipt.md` 只含脱敏计数，不含原图、OCR 原文、逐样本清单或臂标签，模板见 `templates/v1_8x8/review_receipt_template.md`。

## 6. 待 A/B 澄清（不阻塞准备）

1. **`out_of_scope` / 待裁定区域如何进入最终 CSV**：A 的 intake 文档要求待裁定区域先从已确认转录排除，但 `package_v1_reviewed_annotations.py` 要求每个预期区域都存在且 `accepted`、文本非空。若出现此类区域，需要 A/B 指定可执行表示法，不能由 C 私自删除或补写。
2. **多轮 QA 秒数口径**：当前 schema 只有一个 `qa_sec`，建议累计 + `timing_note` 分轮记录，需确认。
3. **返工后二次复核**：改框会改变 `result_sha256`，需明确 A 重新导出与 C 重新生成 review 目录的交接时点。

## 7. 门禁

- B 的 `seed=42` 8+8 名单与 A 的真实初标完成前：不预填任何审核结论、不提前看臂分配、不标注。
- 本任务不激活 admission policy、不合并 PR、不部署、不读取 `locked_test` 做选样或调参。
- 不修改 A 的旧 ZIP/receipt，不修改契约，不生成/覆盖正式 `dataset_id`。
- 复核人身份、Label Studio 账号、个人日程仅走私密渠道；GitHub 只出现 `Mikeys5s` 别名、计数与 PASS/FAIL。
