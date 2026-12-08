# V1 8+8 C 侧独立复核回执（脱敏模板）

> 只填计数与 PASS/FAIL。不得写入原图、OCR 原文、逐样本清单、臂分配、Label Studio 账号数字 ID 或个人联系方式。

## 元数据

- 复核轮次：第 __ 轮
- 复核日期（含时区）：YYYY-MM-DDThh:mm:ss+08:00
- 复核人（公开别名）：Mikeys5s
- 关联冻结记录 SHA-256：`<freeze_record_sha256>`
- 关联 intake receipt SHA-256：`<intake_receipt_sha256>`
- 关联 Label Studio 导出 SHA-256：`<label_studio_export_sha256>`

## 汇总

| 指标 | 数量 |
| --- | --- |
| 任务/图片总数 | 16 |
| 日期框总数 | __ |
| 日期框 accepted | __ |
| 日期框 rework | __ |
| OCR 区域总数 | __ |
| OCR accepted | __ |
| OCR rework | __ |
| 待裁定 / out_of_scope | __ |
| 涉及返工的图片数 | __ |
| 实际 QA 秒数合计 | __ |

## 逐图结果

| review_id | 日期框 | OCR | QA 秒数 | 需返工 | 原因代码（逗号分隔） |
| --- | --- | --- | --- | --- | --- |
| v1-001 | PASS/FAIL | PASS/FAIL | __ | 是/否 |  |
| ... |  |  |  |  |  |

## 结论

- 总体：PASS / FAIL
- 未决问题：无 / 列出需 A/B 澄清项（不含数据内容）
- 门禁声明：本回执不包含臂标签；复核期间未激活 admission、未合并 PR、未读取 locked_test。
