# Native adapter 接口约定（C ↔ B）

> 状态：v1（2026-11-21，C）。B 已在 PR #6 确认三项决策；当前 adapter 仍为 fail-closed 骨架，**没有真实推理**。
> 参考：B 的 `docs/b_native_v0_handoff_draft.md`（Draft PR #18，commit `5019e62`）。

## 1. 组件与运行时

ModelVersion 必须恰好包含两个组件：

| role | runtime | artifact_format | 说明 |
| --- | --- | --- | --- |
| detector | `ultralytics` | `pt` | 训练后的 YOLOv8n 日期检测器 |
| recognizer | `paddleocr` | `pdparams` | 训练后的 PP-OCRv5_mobile_rec |

缺少任一组件、runtime 不符、权重 URI/SHA 缺失时，`NativeAdapter` 构造即拒绝。

## 2. 运行设备与本地路径

- 默认 `device=cpu`；GPU 必须显式设置 `DATALOOP_NATIVE_DEVICE=cuda` 或 `cuda:N`。
- adapter **只读本地文件**，推理时不联网下载；模型下载/校验由注册/部署流程完成。
- 计划的环境变量（API 接线时使用，当前骨架通过构造参数传入）：

| 变量 | 含义 |
| --- | --- |
| `DATALOOP_NATIVE_DEVICE` | `cpu`（默认）、`cuda`、`cuda:N` |
| `DATALOOP_NATIVE_DETECTOR_PATH` | detector 权重本地路径 |
| `DATALOOP_NATIVE_RECOGNIZER_PATH` | recognizer 权重本地路径 |
| `DATALOOP_NATIVE_PIPELINE_PATH` | B 的参考前后处理代码/包路径 |
| `DATALOOP_NATIVE_ARTIFACT_MANIFEST` | `artifact_manifest.json` 路径 |
| `DATALOOP_NATIVE_ARTIFACT_MANIFEST_SHA256` | 可选，清单文件自身的 SHA-256 |

B 的交付包按 `models/<model_id>/` 组织：

```text
models/<model_id>/
  detector/best.pt
  recognizer/best_accuracy.pdparams
  recognizer/resolved_config.yml
  recognizer/dictionary.txt
  pipeline/                  # B 的参考实现，固定版本
  environment.lock
  artifact_manifest.json
  evaluation/
```

## 3. artifact_manifest.json

C 在 `NativeAdapter` 构造时读取并交叉校验：

```json
{
  "model_id": "mdl_...",
  "pipeline_version": "b-pipeline-v1",
  "components": [
    {
      "role": "detector",
      "weights_sha256": "sha256:...",
      "preprocess_version": "b-det-pp-v1",
      "postprocess_version": "b-det-post-v1"
    },
    {
      "role": "recognizer",
      "weights_sha256": "sha256:...",
      "preprocess_version": "b-rec-pp-v1",
      "postprocess_version": "b-rec-post-v1"
    }
  ]
}
```

校验规则：

1. 清单文件存在；若提供 `artifact_manifest_sha256`，文件字节哈希必须一致；
2. `model_id` 与 ModelVersion 一致（若清单提供）；
3. `pipeline_version` 必填，且与 `ModelVersion.pipeline_version` 一致；
4. 两个 role 都存在；`weights_sha256`、`preprocess_version`、`postprocess_version` 与 ModelVersion 组件逐项一致；
5. 任一不符：`AdapterNotConfigured`，**不降级、不回退 Mock**。

## 4. 日期职责与输出

- **B**：detector 预测框 → 原图坐标映射 → crop/padding → OCR 原始文本、置信度、`box_index`。B 不解析日期语义。
- **C**：`normalize_rule_version`、日期归一化/解析、主日期选择、多日期/歧义 warnings。
- V0 先沿用现有 `parsed_output`：全部 OCR 项 + 主 `normalized_date` + `warnings`。
- C 将以**向后兼容的可选 `dates[]`** 扩展：`{kind: production|expiry|unknown, raw_text, normalized_date, date_format, box_index}`；不影响现有 v0.3 消费方。

## 5. 失败语义

- `AdapterNotConfigured`：配置/产物/清单/版本不满足，构造阶段失败；
- `AdapterUnavailable`：运行依赖或实现未就绪（含 CUDA 不可用），`load()`/`predict()` 失败；
- 任何情况下都不返回占位框、占位文本或 Mock 结果。

## 6. 当前测试

`tests/unit/test_adapters.py` 覆盖：缺组件、缺路径、缺文件、错误 runtime、错误设备、清单哈希/版本/组件不匹配、CUDA fail-closed、未加载拒绝预测。运行：

```bash
python -m pytest tests/unit/test_adapters.py -q
```
