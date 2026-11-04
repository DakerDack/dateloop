# DateLoop Contracts

状态：**v0.1 草案**，待 A/B 评审；目标在 G0 末冻结为 v1。

## 文件

| 文件 | 说明 |
| --- | --- |
| `../docs/contracts/data_contract_v1.md` | 人读版数据契约（字段、枚举、不变量、示例） |
| `schemas/common.schema.json` | 公共类型、ID、枚举、Box/OCR/Metrics 等 |
| `schemas/*.schema.json` | 各核心对象的 JSON Schema（Draft 2020-12） |
| `examples/*.json` | 每个对象的合法示例，供契约测试与评审 |
| `openapi.json` | OpenAPI 3.1 草案，引用 `schemas/` 下的 JSON Schema |

## 生成

```bash
python scripts/generate_contracts.py
```

生成器是唯一来源：修改 `docs/contracts/data_contract_v1.md` 与
`scripts/generate_contracts.py` 后重新生成，不要手改 `schemas/`、`examples/`、`openapi.json`。

## 校验

```bash
python -m pytest tests/contract -q
```

覆盖：示例合法性、非法枚举/坐标/必填字段、模型双组件、验证集/测试集分裂、
去重键格式、部署比例、OpenAPI 路径与外部 `$ref` 存在性。

## 版本规则

- v1 内只允许新增可选字段，不改字段语义/类型；
- 破坏性变更走 `schema_version: v2` 与 `/api/v2`；
- 收紧枚举、改坐标定义、改去重公式、改准入字段都属于破坏性变更；
- 冻结后变更需 Issue + A/B 确认。

## 待确认

- B：ONNX 前后处理、指标口径、准入阈值、模型组件是否固定双件套；
- A：Label Studio 标签配置、数据集 manifest、split/group_id、锁定测试集；
- C：JSON Schema 生成器与契约测试的维护方式。
