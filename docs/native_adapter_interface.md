# Native adapter 接口约定（C ↔ B）

> 状态：v2（2026-11-22，C）。B 已确认三项接口；`NativeAdapter` 已在独立 conda 运行时接入 B 的 reference pipeline，并在正式 val 样本上完成真实 load/predict。缺少运行时/权重/源码时仍 fail-closed。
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
- 计划的环境变量（API 接线时使用；当前 `NativeAdapter` 通过构造参数接收）：

| 变量 | 含义 |
| --- | --- |
| `DATALOOP_NATIVE_DEVICE` | `cpu`（默认）、`cuda`、`cuda:N` |
| `DATALOOP_NATIVE_DETECTOR_PATH` | detector 权重本地路径 |
| `DATALOOP_NATIVE_RECOGNIZER_PATH` | recognizer 权重本地路径 |
| `DATALOOP_NATIVE_PIPELINE_PATH` | B 的 `pipeline/` 目录（含 `real_backends.py`） |
| `DATALOOP_NATIVE_PADDLEOCR_SOURCE` | 固定 commit 的 PaddleOCR 源码目录（含 `ppocr/`） |
| `DATALOOP_NATIVE_ARTIFACT_MANIFEST` | `artifact_manifest.json` 路径 |
| `DATALOOP_NATIVE_ARTIFACT_MANIFEST_SHA256` | 可选，清单文件自身的 SHA-256 |

`load()` 会在 CPU/CUDA 校验后导入 B 的 `real_backends.load_raw_pipeline()`；YOLO 权重、OCR checkpoint、`resolved_config.yml`、`dictionary.txt` 与 PaddleOCR 源码缺一不可。Windows 上需先加载 torch 再加载 OpenCV/Albumentations，避免 DLL 冲突。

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
- 支持的印刷格式（2026-11-28 扩展）：
  - 年在前：`YYYY-MM-DD`、`YYYY.MM.DD`、`YYYY/MM/DD`、`YYYY年MM月DD日`；
  - 日在前：`DD/MM/YYYY`、`DD.MM.YYYY`、`DD-MM-YYYY`；
  - 两位年份：`DD.MM.YY`、`DD/MM/YY`、`DD-MM-YY`、`YY.MM.DD`、`YY/MM/DD`、`YY-MM-DD`。两位年份仅接受 2010–2039，避免把 `1.2.3` 等版本号误判为日期。
  - 日/月都 ≤12 时按“日在前”归一化并给出 `ambiguous_day_month`；两位年份给 `ambiguous_two_digit_year`；`DD.MM.YY` 与 `YY.MM.DD` 都合法且结果不同时给 `ambiguous_date_order`；多日期保留 `multiple_dates`。
  - 未解析或日历非法（如 `31/02/2020`）返回 `partial` / `no_date_parsed`，不猜测。
- C 将以**向后兼容的可选 `dates[]`** 扩展：`{kind: production|expiry|unknown, raw_text, normalized_date, date_format, box_index}`；不影响现有 v0.3 消费方。

## 5. 失败语义

- `AdapterNotConfigured`：配置/产物/清单/版本不满足，构造阶段或权重 SHA 校验失败；
- `AdapterUnavailable`：运行依赖或实现未就绪（含 CUDA 不可用），`load()`/`predict()` 失败；
- 任何情况下都不返回占位框、占位文本或 Mock 结果。

### 5.1 部署绑定（2026-11-23 修复，2026-12-02 按模型目录加固）

- adapter 按 `model_id` 缓存，不再使用单一进程级实例；`predict` 只接受与 active `deployment.model_id` 一致的 adapter；
- 每个 model 从受控不可变目录 `NATIVE_MODELS_ROOT/<model_id>/` 加载：
  - `detector/`、`recognizer/` 的相对路径只来自 ModelVersion 组件的 `weights_uri`（必须是 `.../<model_id>/...`，拒绝 `..`/绝对路径/盘符）；
  - `artifact_manifest.json` 与 `artifact_manifest.sha256` 必须存在且字节 SHA 匹配；manifest 的 `model_id`、`weights_path`、`weights_sha256` 必须与 ModelVersion 一致；
  - `pipeline/real_backends.py` 必须存在；不允许调用方传入任意文件路径；
- `load()` 逐个计算本地权重 SHA-256，与 ModelVersion `weights_sha256` 比对；不一致拒绝加载；
- 缓存命中时重验 manifest SHA；权重按 `size+mtime_ns` 检查，变化即重算 SHA，并按 `NATIVE_CACHE_REVALIDATE_SECONDS`（默认 300s）周期性全量重算；任何不一致都会驱逐缓存并 fail-closed；
- native 模式下 `switch` 先预检目标 model 能否加载；`rollback` 先预检目标 deployment 的 model。预检失败返回 503 `MODEL_RUNTIME_UNAVAILABLE`，部署指针不变；
- 因此指针成功但推理仍旧权重的情况被 fail-closed 阻断。
- 相关环境：`NATIVE_MODELS_ROOT`（必填）、`NATIVE_CACHE_REVALIDATE_SECONDS`、`NATIVE_PADDLEOCR_SOURCE`；旧的 `NATIVE_DETECTOR_PATH`/`NATIVE_RECOGNIZER_PATH`/`NATIVE_PIPELINE_PATH`/`NATIVE_ARTIFACT_MANIFEST` 不再使用。

## 6. 当前测试

`tests/unit/test_adapters.py` 覆盖：缺组件、缺路径、缺文件、错误 runtime、错误设备、清单哈希/版本/组件不匹配、CUDA fail-closed、未加载拒绝预测、日期解析与 raw 输出映射。运行：

```bash
python -m pytest tests/unit/test_adapters.py -q
```

## 7. 真实运行时验证（2026-11-22）

- 环境：Windows CPU，conda Python 3.11.18；torch 2.11.0+cpu、ultralytics 8.4.198、paddlepaddle 3.2.0、PaddleOCR 源码 commit `b03f464`。
- 在正式 val 图像上：YOLO 检出 1 个日期框，训练后 OCR 返回 1 条文本，C 侧解析成功，`simulated=False`；与 B 的逐样本报告该样本 `exact=True` 一致。
- CPU 延迟（同一张 val 图，warmup 5 + 30 次）：**p50 482.93 ms，p95 523.28 ms**。
- candidate 模型文件大小：140,478,894 bytes（约 134 MiB），所以 `max_size_bytes` 建议 200 MiB。
- 该验证是**单样本 native load/predict**，不是完整 val 复评、admission 或部署证据；C-side 全量 val 与 admission 仍需执行。
