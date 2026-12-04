# IT-47 双真实模型目录的本机注册前回归

- 日期：2026-12-04
- 目的：在 A 正式冻结/B 审批前，验证新 per-model runtime 能同时解析并加载两份**不同真实权重**，且互不串模型；只做本机内存加载与推理，不注册、不切 active、不读 locked_test。

## 目录

`NATIVE_MODELS_ROOT` 下两份独立目录：

| 模型 | 来源 | 权重 | 状态 |
| --- | --- | --- | --- |
| V0 `mdl_01M81…` | C 已验收 V0 candidate | detector `40bf77563a81…` / recognizer `031f6e22d7ba…` | 仅本机回归 |
| V1 `mdl_01M85…` | B staging 派生目录（IT-46） | detector `d2251653d5b1…` / recognizer `7b84aecb0065…` | `dataset_id=null`，不可注册 |

每份目录包含 `artifact_manifest.json`、`artifact_manifest.sha256`、`detector/`、`recognizer/`、`pipeline/`；V1 的派生审计链见 IT-46。

## 真机结果

同一张授权样例图（非 locked_test）：

| 检查 | 结果 |
| --- | --- |
| V0 model_id / V1 model_id | 不同，均匹配各自 descriptor |
| V0 / V1 detector SHA | 不同，均与各自 manifest 一致 |
| V0 加载 / V1 加载 | 10.3 s / 1.9 s（同进程，V1 复用已加载 runtime） |
| V0 首次推理 | `2019.08.18` → `2019-08-18`，success，`simulated=false` |
| V1 推理 | `2019.08.18` → `2019-08-18`，success，`simulated=false` |
| V1 加载后再次 V0 推理 | 仍为 V0 model_id，输出稳定，未串到 V1 |
| 注册 / 切换 / 准入 | 均未执行 |
| locked_test 读取 | 0 |

> 两个模型对同一张图给出相同 OCR/日期是正常观察，不代表模型等价；本回归只验证目录/权重绑定与加载隔离。

## 失败回归

| 用例 | 结果 |
| --- | --- |
| V0 descriptor 指向不存在的 root | `AdapterNotConfigured`（模型目录缺失） |
| V1 组件 `weights_uri` 使用另一个 model_id | `AdapterNotConfigured`（URI 不在本模型目录） |

另有 12 项单元测试覆盖：缺 manifest、manifest/权重/config SHA 不符、路径穿越、缓存后权重/manifest 替换、周期全量重算。

## 边界

- 两份目录均为 C 侧本机 runtime 布局；V1 是 staging 派生，不是 ModelVersion 注册、不是 admission、不是生产部署。
- 未创建 deployment、未改 admission policy、未读 locked_test。
- 正式 V0↔V1 switch/rollback 仍需 A 正式 `ds_` + B lineage bridge/明确批准。
