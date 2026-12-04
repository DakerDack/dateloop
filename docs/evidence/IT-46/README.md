# IT-46 V1 staging 兼容性对账与不注册 native smoke

- 日期：2026-12-04
- 来源：B 私有 `v1-active-native-staging-r01`（`candidate_staging_not_registrable`，`dataset_id=null`）
- 结论：**兼容性对账 PASS；V1 staging 真实 load/predict PASS；未注册、未切 active、未用 DB/对象存储**

## 1. 只读兼容性对账

原包未修改；`SHA256SUMS.txt` **15/15** 通过。

| 新 runtime 要求 | 原包状态 |
| --- | --- |
| `<model_id>/detector/best.pt` | 有 |
| `<model_id>/recognizer/best_accuracy.pdparams` | 有 |
| `recognizer/resolved_config.yml`、`dictionary.txt` | 有 |
| `pipeline/real_backends.py` | 有 |
| `artifact_manifest.json`（model_id/weights_path/weights_sha256） | 有，且与权重一致 |
| `artifact_manifest.sha256` | **缺，C 派生** |
| ModelVersion 形态 `weights_uri`/runtime/preprocess/postprocess | **缺，C 派生描述文件** |

**B 原始字段缺项：无。** 需要补的只有 C 侧派生文件；原包 SHA 与 manifest SHA 保留，派生 manifest SHA 不冒充原始交付 SHA。

## 2. 派生目录与审计链

- 原始包保持不动；复制出 `derived-model-root/<model_id>/`；
- 增加 `artifact_manifest.sha256`（由原 manifest 字节计算）；
- 增加 `staging_model.json`（由 artifact manifest 生成 weights_uri/runtime/版本映射）；
- `C_DERIVATION.json` 记录原包 SHA、原 manifest SHA、派生 manifest SHA、原因；
- `dataset_id=null`、`registration_permitted=false` 保持不变。

## 3. 真实 staging load/predict

环境：conda `dateloop-native`（CPU），直接 `NativeAdapter`，不经 API/DB/对象存储。

| 检查 | 结果 |
| --- | --- |
| model_id 匹配 | PASS |
| detector 权重 SHA 前缀 | `d2251653d5b1…`，与 staging manifest 一致 |
| recognizer 权重 SHA 前缀 | `7b84aecb0065…`，与 staging manifest 一致 |
| `simulated` | **false**（真实模型） |
| Mock fallback | 无 |
| 样例 1（V0 VAL） | OCR `2019.08.18`，日期 `2019-08-18`，success |
| 样例 2（V1 review 图） | OCR `13/12/2014`，日期 `2014-12-13`，success |
| 加载耗时 / 暖推理 | 30.8 s / 639 ms（首推理 16.4 s） |
| locked_test 读取 | 0 |
| 注册 / 切换 / 准入 | 均未执行 |

## 4. 边界

- 这是 staging 离线 smoke，不是 ModelVersion 注册、不是 admission、不是生产部署。
- 派生描述文件与 manifest SHA 只为本机 runtime；原始包 SHA 不变。
- 未读取 locked_test 样本对象；未修改默认 admission policy。
