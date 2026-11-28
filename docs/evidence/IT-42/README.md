# IT-42 日期解析扩展（DMY / 两位年份 / 中文标记）

- 日期：2026-11-28
- 文件：`services/inference/adapters/native.py::parse_dates`
- 测试：`tests/unit/test_adapters.py`

## 规则

| 类型 | 支持格式 |
| --- | --- |
| 年在前 | `YYYY-MM-DD`、`YYYY.MM.DD`、`YYYY/MM/DD`、`YYYY年MM月DD日` |
| 日在前（四位年） | `DD/MM/YYYY`、`DD.MM.YYYY`、`DD-MM-YYYY` |
| 两位年份 | `DD.MM.YY`、`DD/MM/YY`、`DD-MM-YY`、`YY.MM.DD`、`YY/MM/DD`、`YY-MM-DD` |

- 两位年份只接受 2010–2039；`1.2.3` 这类版本号不匹配。
- 日/月都 ≤12：按日在前归一化，`warnings += ambiguous_day_month`。
- 两位年份：`warnings += ambiguous_two_digit_year`。
- `DD.MM.YY` 与 `YY.MM.DD` 都合法且结果不同：`warnings += ambiguous_date_order`，优先日在前。
- 日历非法（如 `31/02/2020`）：不解析，返回 `partial` + `no_date_parsed`。
- 多日期：保留 `multiple_dates`，主日期取文本中第一个。

## 单元测试

新增 9 项，覆盖：
`13/12/2014`、`04.09.2022`（歧义）、`17/08/22`（两位年+顺序歧义）、`21.08.21`、`31.01.10`、`2026年11月4日`、`1.2.3` 反例、`31/02/2020` 反例、跨格式多日期。

全套：`pytest tests -q` → **146 passed**。

## 真机回归（native API 8090，重启加载新 parser）

| 输入图 OCR | 归一化日期 | 状态 | warnings |
| --- | --- | --- | --- |
| `13/12/2014` | `2014-12-13` | success | `[]` |
| `4.09.2022` | `2022-09-04` | success | `["ambiguous_day_month"]` |

两次均 `simulated=false`，真实 V0 模型；未改权重、未读 locked_test。

## 边界

- 日/月歧义时固定优先“日在前”，只是可审计的默认值，不代表已识别语义；消费方应读取 `warnings`。
- 两位年份只覆盖 2010–2039；更早/更晚的两位年份不会被猜测。
- 不做生产/到期语义区分（`dates[]` 扩展仍待后续）。
