# V0 日期框与 OCR 复核

本说明落实 B 在 Issue #5 确认的日期标注口径。团队确认实际训练所用字典和归一化配置后，再冻结文字系统范围。当前 Label Studio `date_region` 控件继续使用，C 需要核对标签语义和 `label_config_version` 的映射。 [标注口径确认](https://github.com/DakerDack/dateloop/issues/5#issuecomment-6895027710)

## 逐图判定

1. 找到包装上每处清晰可辨的生产日期或有效期。每处日期单独画 `date_region`，同一日期在同一包装上重复印刷时，符合范围的实例都要框选。生产日期和有效期分别画框。
2. 框住属于日期的全部笔画与内部符号。排除 `EXP`、`MFG` 等说明词、批次或产线代码，以及相邻时分秒。点号用于分隔日期与时刻时，日期框和转录均在尾点之前结束。
3. 按框内原文录入 OCR。保留可见的空格、大小写和日期内部分隔符。日期标准化另存，不修改原文。印刷中没有年份时保留当前显示的月日，不补年份。
4. 字符或文字系统超出已确定范围时，在组内复核记录注明 `out_of_scope`、图片编号、区域位置及理由。来源未明确时先记为待裁定。两者都保留原图引用，待裁定区域先从已确认转录中排除。
5. 一张图的日期范围和边界处理都核对后，再由审核人填写 `accepted`、姓名标识和带时区的审核时间。改框后重新导出，刷新与该框关联的 OCR 裁剪，再核对转录。

| 印刷情形 | 日期框与 OCR | 判定示例 |
| --- | --- | --- |
| 日期内部分隔点 | 保留日期内部的点，框覆盖到最后一个日期字符 | `04.18` → `04.18` |
| 日期接时刻 | 右边界在最后一个日期字符之后、连接时刻的点号之前 | `04.18. 12:30` → `04.18` |
| 同一有效期用两种写法印刷 | 两处均清晰且在范围内时，各画一个框 | `2026/04/18` 与 `18APR2026` 各自保留原文 |
| 同一日期也用字典外数字印刷 | 正常审核支持的实例，在复核记录中登记另外的区域 | 当前配置的阿拉伯－印度数字 `U+0660–U+0669` 未收入字典 |

## 反馈回流与标注操作

组内反馈使用集成契约的 13 个 `error_type`。回流任务在 `data.error_types` 中保留全部原始值，同一任务可以有多个值。复核人依据原图决定是否补框、改框、更新 OCR 原文或记录待裁定。Products-Real 项目继续使用 `image` 图片控件和 `label` 矩形控件，唯一的框标签为 `date_region`，训练导出为 YOLO 类别 `0`。下表可供 C 配置反馈项目及 B 统计反馈类别。 [错误类型契约](https://github.com/DakerDack/dateloop/blob/6a5cf77e038d91b6e7ccef36f5238dd219a5b373/docs/contracts/data_contract_v1.md#L864-L873) · [回流任务字段](https://github.com/DakerDack/dateloop/blob/6a5cf77e038d91b6e7ccef36f5238dd219a5b373/apps/api/app/worker.py#L55-L64)

| `error_type` | 复核操作 | 对应审核记录 |
| --- | --- | --- |
| `missed_date_region` | 框住漏检的有效日期并转录 | 新增 `date_region`、裁剪和 OCR 原文 |
| `false_positive_region` | 确认区域的内容；若不属于标注范围，移除误框及关联转录 | 移除对应框和裁剪 |
| `box_offset` | 把边界调整为完整日期区域，重新裁剪并核对原文 | 更新 `date_region` 和裁剪，复核 OCR 原文 |
| `wrong_character` | 逐字符核对并修正错字 | 修正 OCR 原文 |
| `missing_character` | 补录框内漏掉的字符；若日期因框太小被裁掉，先修框 | 修正 OCR 原文，按需要更新框和裁剪 |
| `extra_character` | 删除框内并不存在的字符；若框误含相邻非日期字符，先修框 | 修正 OCR 原文，按需要更新框和裁剪 |
| `format_parse_error` | 对照原图核对转录，原文正确时记录待处理的解析失败 | 保留已核对原文，另记解析问题 |
| `blur` | 判断模糊区域是否仍完整可辨，无法读清时登记原因 | 保留 `blur` 反馈；不可确认的区域转待裁定 |
| `glare` | 核对反光覆盖的位置及其余字符，记录无法判断的部分 | 保留 `glare` 反馈；不可确认的区域转待裁定 |
| `tilt` | 在原图坐标中检查倾斜日期的范围，按可辨认内容复核 | 保留 `tilt` 反馈；必要时修正框 |
| `occlusion` | 标明遮挡范围，遇到字符缺失时登记待裁定 | 保留 `occlusion` 反馈及可见证据 |
| `low_resolution` | 在原图分辨率下核对字符可辨性 | 保留 `low_resolution` 反馈；不可确认的区域转待裁定 |
| `other` | 写明具体问题并记录需改的框、转录或解析项 | 保留 `other` 反馈和复核说明 |

纠错时用原图决定最终标注，用户反馈中的文本和模型预测仍作为参考。`is_correct=true` 的记录按契约保留为已确认反馈，无重标任务。此次映射沿用现有 Products-Real XML；请 C 核对反馈项目的控件配置与 `label_config_version`，并在组内确认项目 ID。 [反馈回流规则](https://github.com/DakerDack/dateloop/blob/6a5cf77e038d91b6e7ccef36f5238dd219a5b373/docs/contracts/data_contract_v1.md#L731-L732)

## 字典核验

当前 B 分支的训练入口继承上游字典。固定的 PaddleOCR commit `b03f46425e8ff4442b268ce449e3eef758146cd4` 指定 `ppocr/utils/dict/ppocrv5_dict.txt`，启用普通空格，`max_text_length` 为 25。该字典的 SHA-256 为 `d1979e9f794c464c0d2e0b70a7fe14dd978e9dc644c0e71f14158cdf8342af1b`。已核对 ASCII 数字 `0–9`、大小写拉丁字母、普通空格和 `-./`；两组阿拉伯－印度数字 `U+0660–U+0669` 与 `U+06F0–U+06F9` 均不在其中。其他字符逐个对照实际字典，并按日期语义判断是否纳入范围。 [B 的训练入口](https://github.com/DakerDack/dateloop/blob/feat/model-evolution/scripts/model_evolution/run_ocr.py) · [固定的上游配置](https://github.com/PaddlePaddle/PaddleOCR/blob/b03f46425e8ff4442b268ce449e3eef758146cd4/configs/rec/PP-OCRv5/PP-OCRv5_mobile_rec.yml) · [固定的上游字典](https://github.com/PaddlePaddle/PaddleOCR/blob/b03f46425e8ff4442b268ce449e3eef758146cd4/ppocr/utils/dict/ppocrv5_dict.txt)

这套上游配置作为当前复核的暂定基线。正式 V0 训练前，由 B 提供该次训练解析后的 `resolved_config.yml`、所用字典及其实际 SHA-256，以及已确定的日期归一化规则版本。按该配置的 `use_space_char` 选择 `--use-space-char` 或 `--no-use-space-char`，并填写实际 `max_text_length`，重新运行审计并保存结果。 [B 的配置确认](https://github.com/DakerDack/dateloop/pull/13#issuecomment-6896199048)

```text
python scripts/audit_ocr_dictionary.py --review-csv PATH_TO_OCR_REVIEW --dictionary PATH_TO_DICTIONARY --use-space-char --max-text-length 25 --output PATH_TO_NEW_REPORT
```

报告单独列出已确认转录和来源转录。若已确认转录为零，或其中出现字典外字符、非法空值、制表符、换行或长度超限，命令返回非零。字典检查只核对字符和长度，逐图审核和裁剪血缘仍需另行验证。OCR exact-match 和 CER 使用原文，日期语义归一化结果按另行约定的版本评价。 [原文评估入口](https://github.com/DakerDack/dateloop/blob/feat/model-evolution/scripts/model_evolution/eval_text.py)
