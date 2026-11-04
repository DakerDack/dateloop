# DateLoop Contracts

状态：**v0.2 草案**；已按 B 2026-11-04 评审修订（组件级规格、AdmissionReport、V0 原生权重），待 A/B 再次确认；目标在 G0 末冻结为 v1。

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

当前 **50 个契约测试**，覆盖：示例合法性、非法枚举/坐标/必填字段、
ModelVersion 恰好 detector+recognizer 双组件、组件级 input_shape/preprocess/postprocess、
framework/artifact_format/runtime 分离、AdmissionReport 非零样本且 eval_split=val、
registered 必须有 passed admission、验证集/测试集分裂、去重键格式、部署比例、
OpenAPI 路径与外部 `$ref` 存在性。

## 版本规则

- v1 内只允许新增可选字段，不改字段语义/类型；
- 破坏性变更走 `schema_version: v2` 与 `/api/v2`；
- 收紧枚举、改坐标定义、改去重公式、改准入字段都属于破坏性变更；
- 冻结后变更需 Issue + A/B 确认。

## 待确认

- B：组件字段命名/取值、指标口径、E2E 定义、准入策略与阈值；V0 原生权重（ONNX 后置）；
- A：Label Studio 标签配置、数据集 manifest、split/group_id、锁定测试集（**仍未回复**）；
- C：Schema/生成器/契约测试维护；G1 后把准入策略落到配置与 API。
