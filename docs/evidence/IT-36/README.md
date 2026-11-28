# IT-36 修复 native adapter 与部署指针的模型绑定

- 日期：2026-11-23
- 触发：B 指出 `_native_adapter` 进程级单例可能在 switch/rollback 后继续使用旧权重，却以新 `model_id` 标记结果。
- 结论：代码已修复并通过 75 项 API/单测；2026-11-28 已完成真实 native API 8090 + Gradio 7861 回归（见下节 Gate #20）。

## 修复

- `_native_adapters` 改为按 `model_id` 缓存；`_get_native_adapter(model_id)` 为目标模型加载对应 pipeline。
- `predict()` 使用 `_native_adapter_for(deployment)`，强制 `adapter.model.model_id == deployment.model_id`；不一致返回 503 `INFERENCE_UNAVAILABLE`。
- `NativeAdapter.load()` 计算本地 detector/recognizer 权重 SHA-256，与 ModelVersion 组件哈希比对；不一致拒绝加载。
- native 模式下：
  - `switch` 先预检目标 model 能否加载，失败返回 503 `MODEL_RUNTIME_UNAVAILABLE`，指针不变；
  - `rollback` 先预检目标 deployment 的 model，失败同样 503，指针不变；
  - 禁止指针成功但推理仍旧模型。

## 回归测试

| 测试 | 断言 |
| --- | --- |
| `test_adapter_is_resolved_for_each_deployment_model` | A/B 两个 deployment 分别解析到对应 adapter |
| `test_predict_rejects_adapter_for_a_different_model` | adapter 与 active model 不一致 → 503，无 Mock 回退 |
| `test_switch_blocks_unloadable_target` | 目标不可加载 → 503 `MODEL_RUNTIME_UNAVAILABLE`，active 不变 |
| `test_rollback_blocks_unloadable_target` | 回滚目标不可加载 → 503，active 不变 |
| `test_native_rejects_weight_sha_mismatch` | 权重字节 SHA 不一致 → `AdapterNotConfigured` |
| `test_native_verifies_actual_weight_hashes` | 正确 SHA 通过 |

全套：**62 契约 + 75 API/单测 = 137**。

## Gate #20 真机回归（2026-11-28）

环境：Docker PG/MinIO/Label Studio + conda `dateloop-native`（CPU）；native API 8090、Gradio 7861。代码 `3e862d9`。

| 检查 | 实测结果 |
| --- | --- |
| `/health/ready` | 200；`inference=native:ok`、`metadata_store=postgres`、`worker=ok`、`label_studio=ok` |
| 真实商品图 predict | 201；1 框；OCR `2019.08.18`；`parse_status=success`；`normalized_date=2019-08-18`；`simulated=false` |
| active 绑定 | 返回 model/deployment 与 active 一致；DB 组件 SHA 与本地权重文件逐字节一致 |
| 不可加载 switch | **503 `MODEL_RUNTIME_UNAVAILABLE`**；active 指针不变 |
| 不可加载 rollback | **503 `MODEL_RUNTIME_UNAVAILABLE`**；active 指针不变 |
| 失败后 predict | 仍为 `simulated=false` 的真实 V0；**无 Mock 回退** |
| Gradio 7861 | 上传同一商品图 → 页面显示真实 model/deployment、`2019-08-18`、`simulated=False` |

证据：`gate20-live.txt`（脱敏终端记录）、`ui-native-gate20.png`（商品图区域已模糊；完整截图仅私密留档）。

## 边界

- 合成测试不依赖私密权重；真实 V0 的 switch→predict→rollback→predict 已在 Gate #20 执行。
- 当前只有一份真实 V0 权重；回滚目标是 Mock 时按设计返回 503，不能用 Mock 冒充 native 推理。
- Gate #20 不改变准入策略、不注册 V1、不构成两份真实权重的成功切换证据。
