# DateLoop 数据契约 v0.3（草案）

> 状态：草案；已按 B 2026-11-04 的评审、2026-11-06 的确认修订（组件规格、正确反馈、准入策略、manifest 拆分），待 A/B 再次确认；目标在 G0 末冻结为 **v1**。
> 负责人：C（在线系统与集成）
> 评审：A（数据与标注）、B（模型与实验）
> 更新日期：2026-11-06
> 关联：`docs/architecture/closed_loop.md`、`contracts/schemas/*.json`、`contracts/openapi.json`

---

## 1. 范围与约定

### 1.1 范围

本文定义 DateLoop 闭环中跨模块传递的数据对象：

1. `Sample`：图片与来源元数据；
2. `Annotation`：检测框 + OCR 转录；
3. `DatasetVersion`：不可变数据集版本与 manifest；
4. `ModelVersion`：可重放的模型版本（检测 + 识别组合）；
5. `PredictionSnapshot`：用户反馈前的不可变预测快照；
6. `Feedback`：用户错误反馈、去重与优先级；
7. `ReannotationTask`：反馈与 Label Studio 任务的映射；
8. `Deployment` / `DeploymentEvent`：模型准入、切换、回滚与审计。

### 1.2 全局约定

| 约定 | 规则 |
| --- | --- |
| 命名 | JSON 字段使用 `snake_case` |
| Schema 版本 | 每个对象必须带 `schema_version: "v1"` |
| ID | 前缀 + ULID（26 字符，Crockford Base32），如 `smp_01J...` |
| 时间 | RFC3339 UTC，带 `Z`，如 `2026-11-04T10:00:00Z` |
| 哈希 | `sha256:<64 位小写十六进制>` |
| 对象 URI | `s3://<bucket>/<key>`（MinIO/S3 兼容）；不存本地绝对路径 |
| 坐标 | 原图像素坐标 `xyxy`；另带 `width`、`height`；导出 YOLO 时再归一化 |
| 置信度 | `0 <= confidence <= 1`，可选 |
| 空值 | 可选字段用 `null`；不要用空字符串表示未知 |
| 枚举 | 未知值必须拒绝（422），不能静默落到 `other` |
| 幂等 | 预测用 `request_id`；反馈用 `Idempotency-Key` + `dedup_key`；LS 任务用 `external_id` |
| 敏感信息 | 不存姓名/手机号/邮箱；反馈只存伪匿名 ID；原图按隐私策略管理 |

### 1.3 ID 前缀

| 对象 | 前缀 | 示例 |
| --- | --- | --- |
| Sample | `smp_` | `smp_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |
| Annotation | `ann_` | `ann_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |
| DatasetVersion | `ds_` | `ds_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |
| ModelVersion | `mdl_` | `mdl_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |
| ModelComponent | `art_` | `art_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |
| Deployment | `dep_` | `dep_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |
| PredictionSnapshot | `snap_` | `snap_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |
| Feedback | `fb_` | `fb_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |
| ReannotationTask | `rtask_` | `rtask_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |
| DeploymentEvent | `evt_` | `evt_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3` |

ID 正则（JSON Schema 使用）：

```text
^(smp|ann|ds|mdl|art|dep|snap|fb|rtask|evt)_[0-9A-HJKMNP-TV-Z]{26}$
```

---

## 2. 公共类型

### 2.1 Box

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| x1 | number | 是 | `0 <= x1 < x2` | 左上 x，原图像素 |
| y1 | number | 是 | `0 <= y1 < y2` | 左上 y |
| x2 | number | 是 | `x2 <= width` | 右下 x |
| y2 | number | 是 | `y2 <= height` | 右下 y |
| label | string | 是 | `date_region` / `batch_code` | 主场景只用 `date_region` |
| confidence | number | 否 | `0..1` | 模型输出或人工置信度 |

### 2.2 OcrItem

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| box_index | integer | 是 | `>=0`，引用 boxes | 该文本所属检测框 |
| raw_text | string | 是 | 原文，保留空格/符号 | 未标准化 |
| normalized_text | string/null | 否 | 标准化结果 | 日期解析用 |
| normalize_rule_version | string | 是 | 如 `date-norm-v1` | 标准化规则版本 |
| null_reason | string/null | 否 | 见枚举 | 无文本/不可读等原因 |
| confidence | number | 否 | `0..1` | OCR 置信度 |

### 2.3 Counts

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| total | integer | 总数 |
| train | integer | 训练集 |
| val | integer | 验证集 |
| locked_test | integer | 锁定测试集 |
| candidate_pool | integer | 候选池 |

不变量：`train + val + locked_test + candidate_pool == total`。

### 2.4 SourceComposition

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| initial_self_capture | integer | 初始自采 |
| public_dataset | integer | 公开数据集 |
| online_feedback | integer | 线上/离线模拟反馈 |
| synthetic | integer | 合成/增强（如有） |

不变量：四项之和等于 `counts.total`；若为离线模拟反馈，必须在 `notes` 中标注 `offline_simulated`。

### 2.5 指标与准入报告

#### DetectionMetrics

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| mAP50 | number/null | 否 | 检测 mAP@0.5 |
| mAP50_95 | number/null | 否 | 检测 mAP@0.5:0.95 |

#### OcrMetrics

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| exact_match | number/null | 否 | OCR 文本完全匹配率 |
| cer | number/null | 否 | 字符错误率 |

#### E2EMetrics

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| accuracy | number/null | 否 | 端到端日期识别准确率 |
| definition_version | string/null | 否 | E2E 分母/日期标准化规则版本 |

#### ValMetrics / TestMetrics

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| eval_dataset_id | string | 是 | 评估所用数据集版本 |
| eval_split | string | 是 | ValMetrics 固定 `val`；TestMetrics 固定 `locked_test` |
| sample_count | integer | 是 | 评估样本数；正式准入必须 > 0 |
| detection | DetectionMetrics/null | 是 | 检测指标 |
| ocr | OcrMetrics/null | 是 | 识别指标 |
| e2e | E2EMetrics/null | 是 | 端到端指标（定义待冻结） |

#### AdmissionMetrics / AdmissionReport

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| policy_version | string | 是 | 版本化准入策略 |
| report_uri | S3Uri | 是 | 准入报告对象 |
| decision | string | 是 | `passed` / `failed` / `pending` |
| evaluated_at | datetime | 是 | |
| model_id | string | 是 | 绑定模型版本 |
| dataset_id | string | 是 | 绑定训练数据版本 |
| component_weights | object[] | 是 | 恰好 2 个 `{artifact_id, weights_sha256}` |
| metrics | AdmissionMetrics | 是 | 准入依据 |
| checks | object | 否 | 附加检查 |

AdmissionMetrics：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| eval_dataset_id | string | 是 | 只能引用验证集所属版本 |
| eval_split | string | 是 | 固定 `val`；不得为 `locked_test` |
| sample_count | integer | 是 | `>=1` |
| detection | object | 是 | 至少 `mAP50`（number） |
| ocr | object | 是 | `exact_match`、`cer`（number） |
| e2e | E2EMetrics/null | 否 | 待统一定义 |

### 2.6 Latency

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| p50_ms | number | 中位延迟 |
| p95_ms | number | 95 分位延迟 |
| device | string | `cpu` / `cuda` |
| batch_size | integer | 批大小（演示通常 1） |
| warmup | integer | 预热次数 |
| runs | integer | 计时次数 |

### 2.7 Component（模型组件）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| artifact_id | string | 是 | `art_...` |
| role | string | 是 | `detector` / `recognizer`；V0 恰好各一个 |
| weights_uri | string | 是 | MinIO 权重路径 |
| weights_sha256 | string | 是 | 权重哈希 |
| framework | string | 是 | 训练框架：`ultralytics` / `paddleocr` / `other` |
| artifact_format | string | 是 | 产物格式：`pt` / `pdparams` / `onnx` / `other` |
| runtime | string | 是 | 推理运行时：`ultralytics` / `paddleocr` / `onnxruntime` / `other` |
| version | string | 是 | 框架/模型版本 |
| input_shape | integer[] | 是 | **CHW，不含 batch**：detector `[3,640,640]`；recognizer `[3,48,320]` |
| preprocess | object | 是 | `{version, color_space, color_conversion, resize_mode, pad_value, pad_stage, normalize{mean,std,scale}}` |
| postprocess | object | 是 | `{version, decode, coordinate_mapping}` |

Preprocess 关键语义：

| 字段 | 规则 |
| --- | --- |
| `color_space` | 输入张量通道顺序：V0 detector/recognizer 均为 `BGR`（OpenCV 读图结果） |
| `color_conversion` | `none` / `BGR_to_RGB` / `RGB_to_BGR`；detector 内部转 RGB 后送 Ultralytics，recognizer 保持 BGR |
| `pad_stage` | `pixel_domain` / `normalized_tensor`；只要 `pad_value` 存在就必须显式声明 |
| detector 顺序 | BGR → letterbox（pad 114，像素域）→ BGR_to_RGB → `/255` |
| recognizer 顺序 | BGR → RecResizeImg → `(pixel/255 - 0.5)/0.5` → pad 0（归一化域） |

> `framework`、`artifact_format`、`runtime` 是不同维度：V0 是 Ultralytics/PaddleOCR 原生权重，ONNX 是后续导出产物。不能用全局 `input_size`/pre/post 版本代替组件级规格。

### 2.8 Optimization

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| kind | string | 是 | `none` / `onnx` / `int8` / `pruned` |
| source_model_id | string/null | 否 | 优化来源模型 |
| accuracy_delta | number/null | 否 | 相对源模型的验证集精度变化 |
| notes | string/null | 否 | 量化/剪枝细节 |

### 2.9 AdmissionPolicy（版本化准入策略）

来源：`configs/admission_policy.json`；由 B 提供真实 val 阈值，C 负责加载与执行。**阈值不硬编码在契约或代码中**。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| schema_version | string | 是 | `v1` |
| policy_version | string | 是 | 如 `admission-v1`；切换请求必须与之匹配 |
| status | string | 是 | `draft` / `active` / `retired` |
| min_sample_count | integer/null | active 必填 | val 评估最少样本数（`>=1`） |
| thresholds | object | 是 | 见下 |
| description / notes | string/null | 否 | |
| created_at | datetime | 是 | |

`thresholds`：`min_detection_map50`、`min_ocr_exact_match`、`max_ocr_cer`、`max_p95_latency_ms`、`max_size_bytes`（均可为 `null`；`active` 时前三项必须为数字）。

规则：

- `status != active` 或任一必需阈值为 `null` ⇒ 切换返回 `409 ADMISSION_POLICY_UNCONFIGURED`；
- `policy_version` 不匹配 ⇒ `409 ADMISSION_POLICY_MISMATCH`；
- 指标低于阈值 ⇒ `409 ADMISSION_BELOW_THRESHOLD`；
- 报告/模型/数据/权重绑定不一致 ⇒ `409 ADMISSION_INVALID`；
- 策略只能由 B 用冻结的 val 指标决定；`locked_test` 永不参与准入。

仓库默认 `configs/admission_policy.json` 为 `draft`，所有阈值 `null`——这是有意为之，防止 Mock 数据被切换成 active。

---

## 3. 核心对象

### 3.1 Sample

用途：描述一张原图及其来源、分组、划分。图片本体在 MinIO，DB 只存引用与哈希。

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| sample_id | string | 是 | PK，`smp_` | |
| schema_version | string | 是 | `v1` | |
| image_uri | string | 是 | `s3://...` | 内容寻址 |
| image_sha256 | string | 是 | `sha256:...` | 原始字节哈希 |
| width | integer | 是 | `>=1` | 原图宽 |
| height | integer | 是 | `>=1` | 原图高 |
| mime | string | 是 | `image/jpeg`/`image/png`/`image/webp` | |
| source | string | 是 | 见枚举 | 来源构成 |
| source_ref | string/null | 否 | URL/仓库/版本 | 公开数据必填 |
| group_id | string/null | 否 | 同包装分组 | 防跨划分泄漏 |
| split | string | 是 | 见枚举 | 单一样本只属于一个 split |
| privacy_flags | string[] | 否 | 如 `contains_batch_code` | 脱敏标记 |
| created_at | datetime | 是 | RFC3339 UTC | |

```json
{
  "schema_version": "v1",
  "sample_id": "smp_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "image_uri": "s3://dateloop-samples/samples/sha256/ab12....jpg",
  "image_sha256": "sha256:ab12....",
  "width": 1920,
  "height": 1080,
  "mime": "image/jpeg",
  "source": "initial_self_capture",
  "source_ref": null,
  "group_id": "pkg_2026_11_batch_a",
  "split": "train",
  "privacy_flags": [],
  "created_at": "2026-11-04T10:00:00Z"
}
```

不变量：

- `image_sha256` 必须与 MinIO 对象内容一致；
- 同一 `group_id` 的样本必须落在同一个 `split`（防泄漏）；
- `locked_test` 与 `train/val/candidate_pool` 不允许存在重复 `sample_id` 或重复近邻；
- 已冻结数据集中的样本 `split` 不可改。

---

### 3.2 Annotation

用途：一张样本的人工/预标注结果，是数据集版本的标注来源。

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| annotation_id | string | 是 | PK，`ann_` | |
| schema_version | string | 是 | `v1` | |
| sample_id | string | 是 | FK → Sample | |
| boxes | Box[] | 是 | 坐标在图内 | 日期区域检测框 |
| ocr | OcrItem[] | 是 | `box_index` 合法 | OCR 转录 |
| annotator_id | string | 是 | 伪匿名 | 标注员/预标注来源 |
| origin | string | 是 | `manual` / `preannotated` | |
| preannotation_snapshot_id | string/null | 否 | `snap_` | DateLoop 模型预标注快照 |
| preannotation_source | object/null | 否 | 见下方 | 公开数据集原始标注来源 |
| review_status | string | 是 | 见枚举 | |
| label_config_version | string | 是 | 如 `ls-date-v1` | 标签语义版本 |
| duration_sec | number/null | 否 | `>=0` | 标注/校正耗时 |
| annotation_sha256 | string | 是 | 内容哈希 | manifest 使用 |
| created_at | datetime | 是 | | |

```json
{
  "schema_version": "v1",
  "annotation_id": "ann_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "sample_id": "smp_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "boxes": [
    {"x1": 100, "y1": 200, "x2": 620, "y2": 260, "label": "date_region"}
  ],
  "ocr": [
    {
      "box_index": 0,
      "raw_text": "2026.11.04",
      "normalized_text": "2026-11-04",
      "normalize_rule_version": "date-norm-v1",
      "null_reason": null,
      "confidence": 0.98
    }
  ],
  "annotator_id": "anon_7f3c",
  "origin": "manual",
  "preannotation_snapshot_id": null,
  "review_status": "accepted",
  "label_config_version": "ls-date-v1",
  "duration_sec": 12.5,
  "annotation_sha256": "sha256:cd34....",
  "created_at": "2026-11-04T10:05:00Z"
}
```

不变量：

- 所有框满足 `0 <= x1 < x2 <= width`、`0 <= y1 < y2 <= height`；
- `ocr[].box_index` 必须指向 `boxes` 的合法下标；
- `origin=preannotated` 时，`preannotation_snapshot_id` 和 `preannotation_source` 必须恰好有一个非空。使用 DateLoop 模型预标注时，快照的 `sample_id` 必须一致。使用公开数据集原始标签初始化预标注时，填写 `preannotation_source`。
- `preannotation_source` 保存原始压缩包字节的 `archive_sha256`、包内标注文件路径 `annotation_path`、原标注文件字节的 `annotation_sha256` 及其中的原始记录键 `record_key`。两个哈希都使用 `sha256:<hex>`。例如 Products-Real 的记录键是其原始标注 JSON 的图片文件名。
- 来源追溯只记录初始化标注从何而来。审核人仍需在 Label Studio 中确认或修正日期框与原文，再按正式发布要求验证审核记录。在线反馈链路继续使用实际快照 ID。
- `annotation_sha256` 由 canonical JSON（boxes + ocr + label_config_version + sample_id）计算；
- 数据集 manifest 每个样本引用一条被接受的 annotation（`review_status=accepted`）。

---

### 3.3 DatasetVersion 与 Manifest

用途：把某轮标注成果冻结成可复用的数据集版本；manifest 是唯一的样本/标注/划分清单。

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| dataset_id | string | 是 | PK，`ds_` | 机器 ID，`ds_` + 26 位 Crockford |
| dataset_alias | string/null | 否 | 如 `ds-v0-initial` | 可选人类可读别名，不替代 `dataset_id` |
| schema_version | string | 是 | `v1` | |
| parent_dataset_id | string/null | 否 | `ds_` | 版本链 |
| manifest_uri | string | 是 | `s3://...` | 只含 train/val/locked_test 行 |
| manifest_sha256 | string | 是 | `sha256:...` | |
| candidate_pool_manifest_uri | string/null | 否 | `s3://...` | 候选池单独 manifest |
| candidate_pool_manifest_sha256 | string/null | 否 | `sha256:...` | |
| counts | Counts | 是 | 见 2.3 | |
| source_composition | SourceComposition | 是 | 见 2.4 | |
| split_policy_version | string | 是 | 如 `split-v1` | 划分规则版本 |
| label_config_version | string | 是 | 与 Annotation 一致 | |
| frozen | boolean | 是 | 发布后为 `true` | |
| created_by | string | 是 | 伪匿名/角色 | |
| created_at | datetime | 是 | | |
| notes | string/null | 否 | 如 `offline_simulated` | |

**ManifestRow**（只允许已标注的 train/val/locked_test）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| sample_id | string | 是 | 全局唯一 |
| group_id | string | 是 | 非空；同一 group 不得跨 split |
| split | string | 是 | `train` / `val` / `locked_test` |
| image_uri | string | 是 | `s3://...`，注册/校验时可检查对象存在 |
| image_sha256 | string | 是 | 冗余校验 |
| annotation_id | string | 是 | 被选中的标注 |
| annotation_sha256 | string | 是 | 冗余校验 |
| annotation_uri | string | 是 | `s3://...`，与标注对象一致 |

Manifest 文件示例：

```json
{
  "schema_version": "v1",
  "dataset_id": "ds_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "parent_dataset_id": "ds_01J8Z3K4Q5R6S7T8V9W0X0AAAAA",
  "created_at": "2026-11-04T12:00:00Z",
  "split_policy_version": "split-v1",
  "label_config_version": "ls-date-v1",
  "rows": [
    {
      "sample_id": "smp_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
      "group_id": "pkg_2026_11_batch_a",
      "split": "train",
      "image_uri": "s3://dateloop-samples/samples/sha256/ab12....jpg",
      "image_sha256": "sha256:ab12....",
      "annotation_id": "ann_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
      "annotation_sha256": "sha256:cd34....",
      "annotation_uri": "s3://dateloop-datasets/annotations/ann_....json"
    }
  ]
}
```

**CandidatePoolManifest**（单独文件，候选池行永不进入训练/调参/准入/locked_test）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| sample_id | string | 是 | 唯一 |
| group_id | string | 是 | 非空 |
| image_uri / image_sha256 | string | 是 | 原图引用 |
| source | string | 是 | 见来源枚举 |
| source_ref | string/null | 否 | 原始仓库/URL |
| annotation_id | string/null | 否 | 未标注时省略 |
| annotation_sha256 / annotation_uri | string/null | 条件 | 只要 `annotation_id` 非空，二者必须为非空字符串 |

候选池 manifest 顶层字段：`schema_version`、`dataset_id`、`created_at`、`rows`、`notes?`。`DatasetVersion` 通过 `candidate_pool_manifest_uri/sha256` 引用它；`counts.candidate_pool` 必须等于其行数。

校验脚本：`python scripts/validate_manifest.py <manifest.json> [--kind candidate_pool] [--check-objects]`，检查 schema、sample_id 唯一、group_id 非空且不跨 split、以及（可选）MinIO 对象存在性。

**Manifest 哈希算法**：

1. 行按 `sample_id` 升序排序；
2. 使用 canonical JSON：`sort_keys=true`、`separators=(",", ":")`、`ensure_ascii=false`、UTF-8；
3. 对 canonical 字节做 SHA256，得到 `manifest_sha256`；
4. 上传到 `s3://dateloop-datasets/<dataset_id>/manifest.json`；
5. 发布后 `frozen=true`，任何改动都产生新 `dataset_id`，不覆盖。

不变量：

- `counts` 与 manifest 行数一致；
- 每个 `sample_id` 在 manifest 中唯一；
- 同一 `group_id` 只出现在一个 split；
- `locked_test` 不允许进入训练/调参/准入；默认只含初始自采/公开数据；
- `online_feedback` 默认进入 `candidate_pool`，不直接进 `locked_test`；
- `source_composition` 之和等于 `counts.total`；
- 父版本必须存在，且 `parent_dataset_id != dataset_id`。

---

### 3.4 ModelVersion

用途：一个可部署、可重放的模型版本；由检测器 + 识别器组成。

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| model_id | string | 是 | PK，`mdl_` | |
| schema_version | string | 是 | `v1` | |
| dataset_id | string | 是 | FK → DatasetVersion | 三元组之一 |
| config_uri | string | 是 | `s3://...` | 训练配置 |
| config_hash | string | 是 | `sha256:...` | 三元组之一 |
| git_commit | string | 是 | 7–64 位 hex | 代码版本（三元组之一） |
| components | Component[] | 是 | **恰好 2 个**，role 唯一：detector + recognizer | 模型组件 |
| pipeline_version | string/null | 否 | 如 `v0-yolo-ppocr` | 管线版本，不替代组件规格 |
| val_metrics | ValMetrics | 是 | `eval_split=val`；正式准入需 `sample_count>0` 且 detection/ocr 非空 | **准入只看这里** |
| test_metrics | TestMetrics/null | 否 | `eval_split=locked_test` | 只记录，不参与准入 |
| admission | AdmissionReport/null | 否 | `status=registered` 时必填且 `decision=passed` | 准入报告 |
| latency_ms | Latency/null | 否 | | C 基准脚本产出 |
| size_bytes | integer/null | 否 | `>=0` | 模型总体积 |
| optimization | Optimization/null | 否 | | ONNX/INT8 等后续优化 |
| eval_script_commit | string | 是 | 与 git_commit 同格式 | 评估脚本版本 |
| environment_lock_uri | string | 是 | `s3://...` | 依赖锁/镜像信息 |
| status | string | 是 | `candidate/registered/retired` | |
| created_by | string | 是 | | |
| created_at | datetime | 是 | | |

> V0 组件：YOLOv8n（Ultralytics，640×640，letterbox） + PP-OCRv5_mobile_rec（PaddleOCR，[3,48,320]，BGR/RecResizeImg/CTCLabelDecode）。V0 不要求 ONNX；`artifact_format` 记录原生 `pt`/`pdparams`，ONNX 作为后续导出。

```json
{
  "schema_version": "v1",
  "model_id": "mdl_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "dataset_id": "ds_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "config_uri": "s3://dateloop-models/mdl_.../config.json",
  "config_hash": "sha256:ef56....",
  "git_commit": "515f816260cc20226b5ccf8a8c308b35f771a86a",
  "components": [
    {
      "artifact_id": "art_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
      "role": "detector",
      "weights_uri": "s3://dateloop-models/mdl_.../detector.pt",
      "weights_sha256": "sha256:11aa....",
      "framework": "ultralytics",
      "artifact_format": "pt",
      "runtime": "ultralytics",
      "version": "yolov8n",
      "input_shape": [640, 640],
      "preprocess": {
        "version": "det-pp-v1",
        "color_space": "RGB",
        "resize_mode": "letterbox",
        "pad_value": 114,
        "normalize": {"mean": [0, 0, 0], "std": [1, 1, 1], "scale": 0.0039215686}
      },
      "postprocess": {
        "version": "det-post-v1",
        "decode": "yolo",
        "coordinate_mapping": "letterbox_to_original"
      }
    },
    {
      "artifact_id": "art_01J8Z3K4Q5R6S7T8V9W0X1Y2Z4",
      "role": "recognizer",
      "weights_uri": "s3://dateloop-models/mdl_.../ocr_rec.pdparams",
      "weights_sha256": "sha256:22bb....",
      "framework": "paddleocr",
      "artifact_format": "pdparams",
      "runtime": "paddleocr",
      "version": "PP-OCRv5_mobile_rec",
      "input_shape": [3, 48, 320],
      "preprocess": {
        "version": "ocr-pp-v1",
        "color_space": "BGR",
        "resize_mode": "RecResizeImg",
        "pad_value": null,
        "normalize": {"mean": [0.5, 0.5, 0.5], "std": [0.5, 0.5, 0.5], "scale": 1.0}
      },
      "postprocess": {
        "version": "ocr-post-v1",
        "decode": "ctc",
        "coordinate_mapping": "none"
      }
    }
  ],
  "pipeline_version": "v0-yolo-ppocr",
  "val_metrics": {
    "eval_dataset_id": "ds_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
    "eval_split": "val",
    "sample_count": 120,
    "detection": {"mAP50": 0.82, "mAP50_95": 0.55},
    "ocr": {"exact_match": 0.91, "cer": 0.04},
    "e2e": {"accuracy": 0.88, "definition_version": "e2e-v1"}
  },
  "test_metrics": null,
  "admission": null,
  "latency_ms": {"p50_ms": 180, "p95_ms": 320, "device": "cpu", "batch_size": 1, "warmup": 5, "runs": 30},
  "size_bytes": 25165824,
  "optimization": {"kind": "none", "source_model_id": null, "accuracy_delta": null, "notes": "V0 native weights"},
  "eval_script_commit": "515f816260cc20226b5ccf8a8c308b35f771a86a",
  "environment_lock_uri": "s3://dateloop-models/mdl_.../environment.lock",
  "status": "candidate",
  "created_by": "B",
  "created_at": "2026-11-04T13:00:00Z"
}
```

AdmissionReport 示例：

```json
{
  "policy_version": "admission-v1",
  "report_uri": "s3://dateloop-models/mdl_.../admission_report.json",
  "decision": "passed",
  "evaluated_at": "2026-11-04T13:30:00Z",
  "model_id": "mdl_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "dataset_id": "ds_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "component_weights": [
    {"artifact_id": "art_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3", "weights_sha256": "sha256:11aa...."},
    {"artifact_id": "art_01J8Z3K4Q5R6S7T8V9W0X1Y2Z4", "weights_sha256": "sha256:22bb...."}
  ],
  "metrics": {
    "eval_dataset_id": "ds_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
    "eval_split": "val",
    "sample_count": 120,
    "detection": {"mAP50": 0.82, "mAP50_95": 0.55},
    "ocr": {"exact_match": 0.91, "cer": 0.04},
    "e2e": {"accuracy": 0.88, "definition_version": "e2e-v1"}
  },
  "checks": {"val_metrics_present": true}
}
```

不变量：

- `dataset_id` 必须存在且 `frozen=true`；
- `config_hash` 与 `config_uri` 内容一致；
- `components` 恰好 2 个，detector/recognizer 各一个；每个组件携带自己的 `input_shape`/preprocess/postprocess；
- 每个组件 `weights_sha256` 与对象内容一致；注册时校验对象存在；
- `val_metrics.eval_split == "val"`；`test_metrics` 只能为 `locked_test`；
- **准入/切换只能读 `val_metrics` 与 `admission.metrics`；`admission.metrics.eval_split` 必须为 `val`，`sample_count >=1`**；
- `admission.model_id` / `dataset_id` 必须与模型注册记录一致；`component_weights` 的 `artifact_id`/`weights_sha256` 必须与组件一致；
- `status=registered` 时 `admission` 必填且 `decision=passed`；
- `optimization.source_model_id` 必须存在，且 `accuracy_delta` 在验证集上计算；
- `retired` 不删除产物。

---

### 3.5 PredictionSnapshot

用途：保存某次推理的不可变结果，供反馈引用与事后审计。

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| snapshot_id | string | 是 | PK，`snap_` | |
| schema_version | string | 是 | `v1` | |
| request_id | string | 是 | 唯一 | 请求追踪 |
| sample_id | string/null | 否 | 新上传可为空 | |
| deployment_id | string | 是 | FK → Deployment | 当时生效版本 |
| model_id | string | 是 | FK → ModelVersion | |
| image_sha256 | string | 是 | | 原图哈希 |
| image_uri | string | 是 | | 原图留存 |
| raw_output_uri | string | 是 | | 原始推理输出 JSON |
| parsed_output | object | 是 | 见下 | 解析后的结构化结果 |
| latency_ms | number | 是 | `>=0` | |
| preprocess_version | string | 是 | | |
| postprocess_version | string | 是 | | |
| simulated | boolean | 是 | mock 推理必须 `true` | |
| created_at | datetime | 是 | | |

`parsed_output`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| detections | array | `{box, label, score}` |
| ocr | array | `{box_index, text, normalized_text, score}` |
| normalized_date | string/null | `YYYY-MM-DD` 或 `YYYY-MM` 等 |
| date_format | string/null | 识别到的格式 |
| parse_status | string | `success/partial/failed` |
| warnings | string[] | 如 `low_confidence` |

不变量：

- 快照写入后不可修改；反馈只能引用已存在的快照；
- `image_sha256` 与对象一致；
- `deployment_id` / `model_id` 必须当时存在；
- `simulated=true` 的预测不得用于真实模型指标或演示结论。

---

### 3.6 Feedback

用途：用户对某次预测的错误反馈；驱动回流与主动选样。

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| feedback_id | string | 是 | PK，`fb_` | |
| schema_version | string | 是 | `v1` | |
| snapshot_id | string | 是 | FK → PredictionSnapshot | 必须引用不可变快照 |
| sample_id | string | 是 | | 冗余 |
| image_sha256 | string | 是 | | 冗余，审计 |
| model_id | string | 是 | | 当时模型 |
| deployment_id | string | 是 | | 当时部署 |
| is_correct | boolean/null | 否 | 显式判定 | `true`=正确；`false`/缺省=有误/旧客户端 |
| error_types | string[] | 条件 | 去重，最多 13 个 | `is_correct=true` 时必须为空；否则至少 1 个 |
| corrected_text | string/null | 否 | 标准化后 | 可选改正文本 |
| corrected_boxes | Box[]/null | 否 | 图内坐标 | 可选 |
| comment | string/null | 否 | 长度限制 | |
| reporter_pseudo_id | string | 是 | 伪匿名 | 不存个人信息 |
| report_count | integer | 是 | `>=1` | 重复上报合并 |
| dedup_key | string | 是 | 唯一 | 见第 6 节 |
| priority | number | 是 | `>=0` | 排序用 |
| status | string | 是 | 见枚举 | |
| ls_task_id | string/null | 否 | | 冗余，详情见 rtask |
| created_at | datetime | 是 | | |
| updated_at | datetime | 是 | | |

```json
{
  "schema_version": "v1",
  "feedback_id": "fb_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "snapshot_id": "snap_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "sample_id": "smp_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "image_sha256": "sha256:ab12....",
  "model_id": "mdl_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "deployment_id": "dep_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "is_correct": false,
  "error_types": ["wrong_character", "glare"],
  "corrected_text": "2026-11-04",
  "corrected_boxes": null,
  "comment": "反光导致 0 被识别成 8",
  "reporter_pseudo_id": "anon_7f3c",
  "report_count": 1,
  "dedup_key": "sha256:33cc....",
  "priority": 4.0,
  "status": "pending",
  "ls_task_id": null,
  "created_at": "2026-11-04T14:00:00Z",
  "updated_at": "2026-11-04T14:00:00Z"
}
```

正确反馈示例（`is_correct=true`）：

```json
{
  "schema_version": "v1",
  "feedback_id": "fb_01J8Z3K4Q5R6S7T8V9W0X1Y2Z4",
  "snapshot_id": "snap_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "sample_id": "smp_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "image_sha256": "sha256:ab12....",
  "model_id": "mdl_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "deployment_id": "dep_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "is_correct": true,
  "error_types": [],
  "corrected_text": null,
  "corrected_boxes": null,
  "comment": null,
  "reporter_pseudo_id": "anon_7f3c",
  "report_count": 1,
  "dedup_key": "sha256:44dd....",
  "priority": 0.0,
  "status": "confirmed",
  "ls_task_id": null,
  "created_at": "2026-11-04T14:05:00Z",
  "updated_at": "2026-11-04T14:05:00Z"
}
```

不变量：

- 只能引用已存在且不可变的 `snapshot_id`；
- `dedup_key` 唯一；重复上报只增加 `report_count` / `priority`；
- `corrected_text` 先标准化再计算 `dedup_key`；
- 状态迁移必须符合状态机；`converted` 后不可回退到 `pending`；
- 反馈样本只能进入候选池；不得直接进入 `locked_test` 或训练集；
- `is_correct=true` ⇒ `error_types=[]` 且 `status=confirmed`、`priority=0`，**不创建** `ReannotationTask`、不进入 Label Studio、不参与主动学习选样；
- `is_correct=false` 或字段缺省 ⇒ 至少 1 个 `error_type`，走原有 worker 回流；
- 同一快照先提交有误、后提交正确时，worker 以最新状态为准，跳过已 `confirmed` 的记录。

---

### 3.7 ReannotationTask

用途：反馈与 Label Studio 任务的映射，保证重试幂等。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| task_link_id | string | 是 | PK，`rtask_` |
| schema_version | string | 是 | `v1` |
| feedback_id | string | 是 | FK → Feedback，唯一 |
| ls_project_id | string | 是 | Label Studio 项目 |
| ls_task_id | string/null | 否 | LS 返回的 task id；`synced` 时必填 |
| external_id | string | 是 | 固定为 `feedback_id` |
| sync_status | string | 是 | `pending/synced/failed` |
| attempts | integer | 是 | `>=0` |
| last_error | string/null | 否 | 最近错误摘要 |
| next_retry_at | datetime/null | 否 | 重试时间 |
| created_at | datetime | 是 | |
| synced_at | datetime/null | 否 | |

不变量：

- `external_id == feedback_id`；
- 一个 `feedback_id` 最多一条 `rtask`；
- 同一 `ls_project_id` 下 `ls_task_id` 唯一；
- `sync_status=synced` 时 `ls_task_id`/`synced_at` 必填。

---

### 3.8 Deployment

用途：记录某个模型版本作为可服务版本的生命周期。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| deployment_id | string | 是 | PK，`dep_` |
| schema_version | string | 是 | `v1` |
| model_id | string | 是 | FK → ModelVersion |
| status | string | 是 | `candidate/active/rolled_back/retired` |
| previous_deployment_id | string/null | 否 | 回滚目标 |
| admission_report_uri | string/null | 否 | 准入报告 |
| traffic_ratio | number | 是 | `0..100`；演示固定 100 |
| activated_at | datetime/null | 否 | |
| operator | string | 是 | 操作者角色/伪匿名 |
| reason | string/null | 否 | 切换/回滚原因 |
| created_at | datetime | 是 | |

不变量：

- 同一时刻仅一个 `active`（部分唯一索引）；
- `status=active` 时 `activated_at` 必填；
- 回滚目标 `previous_deployment_id` 必须存在且模型产物哈希可校验；
- 切换/回滚只改 `deployments` 与 `deployment_events`，不改数据/模型版本。

---

### 3.9 DeploymentEvent

用途：append-only 审计。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| event_id | string | 是 | PK，`evt_` |
| schema_version | string | 是 | `v1` |
| deployment_id | string | 是 | FK → Deployment |
| event_type | string | 是 | `switch/rollback/health_fail/admission_pass/admission_fail` |
| from_model_id | string/null | 否 | |
| to_model_id | string/null | 否 | |
| operator | string | 是 | |
| reason | string/null | 否 | |
| result | string | 是 | `success/failed` |
| created_at | datetime | 是 | |

不变量：`deployment_events` 只追加，不更新/删除；失败事件也必须记录。

---

### 3.10 AuditLog（可选，按需实现）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| audit_id | string | `audit_...` |
| schema_version | string | `v1` |
| actor | string | 伪匿名 |
| action | string | `publish_dataset/register_model/switch/rollback/...` |
| object_type | string | `dataset/model/deployment/feedback` |
| object_id | string | |
| request_id | string | |
| details_sha256 | string/null | 详情哈希（详情另存） |
| created_at | datetime | |

---

## 4. 枚举

| 枚举 | 值 | 说明 |
| --- | --- | --- |
| `source` | `initial_self_capture`, `public_dataset`, `online_feedback`, `synthetic` | 来源构成 |
| `split` | `train`, `val`, `locked_test`, `candidate_pool` | Sample 的单一 split |
| `annotated_split` | `train`, `val`, `locked_test` | ManifestRow 只允许这三种；候选池单独 manifest |
| `admission_policy_status` | `draft`, `active`, `retired` | 准入策略生命周期 |
| `mime` | `image/jpeg`, `image/png`, `image/webp` | |
| `origin` | `manual`, `preannotated` | |
| `review_status` | `pending`, `accepted`, `corrected`, `rejected` | |
| `box_label` | `date_region`, `batch_code` | 主场景日期 |
| `error_type` | 见下表 | 反馈错误类型 |
| `feedback_status` | `pending`, `syncing`, `converted`, `confirmed`, `failed`, `rejected` | `confirmed` = 用户确认正确，不回流 |
| `sync_status` | `pending`, `synced`, `failed` | |
| `model_status` | `candidate`, `registered`, `retired` | |
| `deployment_status` | `candidate`, `active`, `rolled_back`, `retired` | |
| `deployment_event_type` | `switch`, `rollback`, `health_fail`, `admission_pass`, `admission_fail` | |
| `parse_status` | `success`, `partial`, `failed` | |
| `null_reason` | `no_text`, `unreadable`, `out_of_scope`, `other` | |
| `optimization_kind` | `none`, `onnx`, `int8`, `pruned` | |
| `component_role` | `detector`, `recognizer` | |
| `framework` | `ultralytics`, `paddleocr`, `other` | 训练框架 |
| `artifact_format` | `pt`, `pdparams`, `onnx`, `other` | 产物格式 |
| `runtime` | `ultralytics`, `paddleocr`, `onnxruntime`, `other` | 推理运行时 |
| `color_space` | `BGR`, `RGB` | 组件输入通道顺序 |
| `color_conversion` | `none`, `BGR_to_RGB`, `RGB_to_BGR` | 组件内部通道转换 |
| `pad_stage` | `pixel_domain`, `normalized_tensor` | padding 发生在归一化前/后 |
| `resize_mode` | `letterbox`, `RecResizeImg`, `resize`, `none` | 组件预处理 |
| `decode_mode` | `yolo`, `ctc` | 组件后处理 |
| `coordinate_mapping` | `letterbox_to_original`, `none` | 组件后处理 |
| `device` | `cpu`, `cuda` | |

> `framework`、`artifact_format`、`runtime` 是三个独立维度。V0 使用 Ultralytics/PaddleOCR 原生权重；ONNX 是后续导出产物，不能把 `framework` 写成 `onnx`。

**错误类型**：

| 分组 | 值 |
| --- | --- |
| 检测 | `missed_date_region`, `false_positive_region`, `box_offset` |
| OCR | `wrong_character`, `missing_character`, `extra_character`, `format_parse_error` |
| 图像 | `blur`, `glare`, `tilt`, `occlusion`, `low_resolution` |
| 其他 | `other` |

> 该枚举同时用于 UI 错误控件、Label Studio 标签配置、B 的主动学习分层统计。冻结后新增需发 Issue 并通知 A/B。

---

## 5. 关系图

```mermaid
erDiagram
  SAMPLE ||--o{ ANNOTATION : has
  SAMPLE ||--o{ PREDICTION_SNAPSHOT : produces
  DATASET_VERSION ||--o{ DATASET_MEMBER : contains
  SAMPLE ||--o{ DATASET_MEMBER : member
  MODEL_VERSION }o--|| DATASET_VERSION : trained_on
  DEPLOYMENT }o--|| MODEL_VERSION : activates
  PREDICTION_SNAPSHOT }o--|| DEPLOYMENT : served_by
  FEEDBACK }o--|| PREDICTION_SNAPSHOT : references
  FEEDBACK ||--o| REANNOTATION_TASK : syncs_to
  DEPLOYMENT ||--o{ DEPLOYMENT_EVENT : audit
```

---

## 6. 去重与优先级

### 6.1 去重键

```text
dedup_key = sha256(
  "v1|" +
  image_sha256 + "|" +
  deployment_id + "|" +
  model_id + "|" +
  ",".join(sorted(unique(error_types))) + "|" +
  normalized_corrected_text
) -> "sha256:<hex>"
```

标准化规则（`date-norm-v1`）：

1. Unicode NFKC；
2. 去首尾空白；
3. 连续空白压缩为单个空格；
4. `corrected_text` 为 `null` 时按空串参与哈希。

### 6.2 优先级

```text
priority = base_severity(error_types)
         + log2(1 + report_count)
         + recency_bonus
```

建议配置（`configs/feedback.yaml`，待 B/A 评审）：

```yaml
version: v1
priority:
  base:
    missed_date_region: 3
    wrong_character: 3
    missing_character: 3
    false_positive_region: 2
    box_offset: 2
    extra_character: 2
    format_parse_error: 2
    blur: 1
    glare: 1
    tilt: 1
    occlusion: 1
    low_resolution: 1
    other: 0
  report_count_weight: 1.0
  recency_half_life_hours: 24
worker:
  poll_interval_sec: 2
  max_attempts: 5
  backoff_base_sec: 5
```

### 6.3 状态机

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> syncing: worker 领取
  syncing --> converted: LS 任务创建成功
  syncing --> failed: LS API 失败
  failed --> syncing: 重试（指数退避）
  failed --> rejected: 超过最大重试/人工驳回
  pending --> rejected: 人工驳回
  converted --> [*]
  rejected --> [*]
```

---

## 7. 幂等与并发

| 场景 | 幂等键 | 规则 |
| --- | --- | --- |
| 预测 | `request_id` | 同 `request_id` 返回同一快照（可选实现） |
| 反馈 | `Idempotency-Key` + `dedup_key` | 唯一索引；重复上报合并 |
| LS 任务 | `external_id=feedback_id` | LS 侧防重复；C 侧 `rtask.feedback_id` 唯一 |
| 数据集发布 | `dataset_id` | 已存在且 `frozen` 则返回 409 |
| 模型注册 | `model_id` | 已存在则 409 |
| 切换/回滚 | `deployment_id` + 事件 | 锁内原子替换；审计追加 |

Worker 领取任务：

```sql
SELECT * FROM feedback
WHERE status IN ('pending','failed')
  AND (next_retry_at IS NULL OR next_retry_at <= now())
ORDER BY priority DESC, created_at ASC
LIMIT 10
FOR UPDATE SKIP LOCKED;
```

---

## 8. API 契约摘要

完整 OpenAPI 在 `contracts/openapi.json`（待生成）。所有 API 前缀 `/api/v1`，错误模型统一：

```json
{
  "code": "SNAPSHOT_NOT_FOUND",
  "message": "snapshot does not exist",
  "details": {},
  "request_id": "req_01J8..."
}
```

| 方法 | 路径 | 用途 | 鉴权 | 幂等 |
| --- | --- | --- | --- | --- |
| GET | `/health` | 存活 | 无 | - |
| GET | `/health/ready` | DB/MinIO/模型/LS 就绪 | 无 | - |
| POST | `/api/v1/predict` | 上传图片或 sample_id 推理 | 内部 token | request_id |
| GET | `/api/v1/predictions/{snapshot_id}` | 读取快照 | 内部 token | - |
| POST | `/api/v1/feedback` | 提交/合并反馈 | 内部 token | Idempotency-Key |
| GET | `/api/v1/feedback/{feedback_id}` | 状态查询 | 内部 token | - |
| POST | `/api/v1/feedback/{feedback_id}/sync` | 手动触发单条回流 | 内部 token | feedback_id |
| GET | `/api/v1/feedback/stats` | 待处理/同步/错误类型统计 | 内部 token | - |
| POST | `/api/v1/datasets/publish` | 发布不可变数据集版本 | 内部 token | dataset_id |
| GET | `/api/v1/datasets` / `/{id}` | 版本列表/详情 | 内部 token | - |
| POST | `/api/v1/models` | 注册候选模型 | 内部 token | model_id |
| GET | `/api/v1/models` / `/{id}` | 列表/详情（重放用） | 内部 token | - |
| GET | `/api/v1/admission/policy` | 读取当前准入策略（版本/状态/阈值） | admin token | - |
| POST | `/api/v1/deployments/switch` | 准入 + 切换 active | admin token | deployment_id |
| POST | `/api/v1/deployments/rollback` | 回滚 | admin token | deployment_id |
| GET | `/api/v1/deployments` / `/audit` | 状态/审计 | admin token | - |
| GET | `/api/v1/media/{token}` | 签名图片流（供 LS/浏览器） | 短时签名 | - |

**反馈请求示例**：

```json
{
  "snapshot_id": "snap_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "error_types": ["wrong_character", "glare"],
  "corrected_text": "2026-11-04",
  "comment": "反光导致 0 被识别成 8",
  "reporter_pseudo_id": "anon_7f3c"
}
```

正确反馈请求示例：

```json
{
  "snapshot_id": "snap_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "is_correct": true,
  "error_types": [],
  "reporter_pseudo_id": "anon_7f3c"
}
```

**反馈响应示例**：

```json
{
  "feedback_id": "fb_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "report_count": 2,
  "status": "pending",
  "priority": 4.0
}
```

**切换请求示例**：

```json
{
  "model_id": "mdl_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
  "admission_report_uri": "s3://dateloop-models/mdl_.../admission_report.json",
  "admission_policy_version": "admission-v1",
  "reason": "G3 V2 验证集提升",
  "operator": "C"
}
```

切换前必须校验：准入报告存在；`decision=passed`；`metrics.eval_split=val`；`metrics.sample_count>=1`；检测/OCR 指标非空；报告中的 `model_id`/`dataset_id`/权重 SHA256 与注册记录一致。阈值来自版本化 admission policy，不在契约里硬编码。

`Idempotency-Key` 与 `dedup_key` 分工：

- `Idempotency-Key`：同一客户端请求重试，key 相同且 payload 相同返回原结果；key 相同但 payload 不同返回 409。
- `dedup_key`：跨用户/跨时间的同类问题聚合，只增加 `report_count` 与优先级，不重复建 LS 任务。

**状态码**：

| 状态码 | 场景 |
| --- | --- |
| 200 | 成功 |
| 201 | 创建成功（快照/反馈/数据集/模型/部署） |
| 400 | 请求格式错误 |
| 401 | 未认证 |
| 403 | 无权限（如非 admin 切换） |
| 404 | 资源不存在（含无权限访问的私有资源） |
| 409 | 幂等冲突/已存在/状态非法 |
| 422 | 枚举/坐标/字段校验失败 |
| 503 | LS/DB/MinIO/模型不可用 |

**鉴权**：

- readiness 必须区分“数据库服务可用”和“元数据已持久化”；内存 store 必须显式报告 `metadata_store=memory`，不能冒充已持久化。
- `Authorization: Bearer <INTERNAL_API_TOKEN>`：预测、反馈、数据集、模型注册；
- `Authorization: Bearer <ADMIN_API_TOKEN>`：切换/回滚/审计；
- `Idempotency-Key`：反馈请求必填（客户端生成 UUID）；
- 管理端 token 与普通 token 分开，不写入前端。

---

## 9. 数据资产与 manifest 规则

1. **不可变**：发布后 `frozen=true`；修改产生新 `dataset_id`。
2. **来源审计**：`source_composition` 记录初始自采/公开/线上回流/合成数量。
3. **划分隔离**：同一 `group_id` 只能在一个 split；`locked_test` 不与候选池/训练集重复。
4. **测试集锁定**：`locked_test` 名单与 `manifest_sha256` 由 A 冻结；C/B 不得用于训练、调参、准入或模型选择。
5. **反馈入池**：线上/离线反馈默认进 `candidate_pool`；经 A 近重复检测与复核后才可能进入 train/val。
6. **脱敏**：公开仓库不提交原始图片、权重、`.env`；截图中的 IP/Token/用户名打码。

---

## 10. 版本治理

| 规则 | 说明 |
| --- | --- |
| `schema_version` | 当前 `v1`；所有对象必带 |
| 向后兼容 | v1 内只允许新增可选字段；不改字段语义/类型 |
| 破坏性变更 | 新建 `/api/v2` 与 `schema_version: v2`；旧版本至少保留一个迭代 |
| 冻结 | G0 末冻结 v1；冻结后变更需 Issue + A/B 确认 |
| 契约测试 | JSON Schema 校验、非法枚举拒绝、坐标越界、版本字段、幂等冲突 |
| 生成物 | `contracts/openapi.json` 由 FastAPI 导出；PR 需 diff |
| 弃用 | 字段弃用先标记，至少保留一个迭代后再删除 |

---

## 11. 待 A/B 确认的问题

| 问题 | 负责人 | 影响 |
| --- | --- | --- |
| ~~模型组件是否固定为 detector + recognizer 两件套~~ | B | **已确认**：恰好两个，V0 = YOLOv8n + PP-OCRv5_mobile_rec |
| ~~组件字段命名/取值（input_shape、preprocess/postprocess、artifact_format、runtime）~~ | B | **已确认**（2026-11-06）：CHW `[3,640,640]`/`[3,48,320]`、BGR、pad 阶段、预处理顺序 |
| ONNX 导出与逐样本一致性/延迟验证 | B | V0 不前置；后续叠加，C 保留 `artifact_format=onnx`/`runtime=onnxruntime` |
| 验证集指标与准入阈值；E2E 分母/日期标准化定义 | B | 准入策略与报告；C 不臆造阈值 |
| 训练配置格式与 `config_hash` 计算方式 | B | 三元组重放 |
| 权重交付方式与哈希；MinIO/S3 对象路径 | B | ModelVersion 注册/产物校验 |
| Label Studio 项目/标签配置/Token/测试样例 | A | **仍未回复**；C-03/G4 |
| 数据集 manifest 字段、split 策略、`group_id` 规则 | A | **仍未回复**；DatasetVersion/泄漏核查 |
| 锁定测试集名单/哈希与冻结流程 | A | **仍未回复**；评估隔离 |
| 反馈错误类型是否满足主动学习分层统计 | B/A | 13 个原始枚举保留；feedback_score 映射待 B 定义 |
| 批次码是否纳入 `box_label`/OCR 字段 | A/B | 主场景范围 |
| 线上反馈是否允许进入 locked_test（默认否） | A/B | 评估有效性 |

---

## 12. 变更日志

| 日期 | 版本 | 变更 | 作者 |
| --- | --- | --- | --- |
| 2026-11-04 | v0.1 | 初稿：约定、7 个核心对象、枚举、去重/优先级、API 摘要、manifest、版本治理 | C |
| 2026-11-04 | v0.2 | 按 B 评审修订：Component 级规格、恰好双组件、framework/artifact_format/runtime 分离、指标拆分、AdmissionReport/策略、locked_test 可执行约束、Idempotency-Key 语义 | C |
| 2026-11-06 | v0.3 | 按 B 2026-11-06 确认：CHW `input_shape`、`color_conversion`/`pad_stage` 语义、`is_correct` 正确反馈与 `confirmed` 状态、AdmissionPolicy（draft/active/retired）、manifest 仅含已标注 split + 独立 candidate_pool manifest、`dataset_alias`、manifest 行强制 `group_id`/`image_uri`/`annotation_uri`、`/admission/policy` | C |
