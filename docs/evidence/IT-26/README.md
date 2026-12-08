# IT-26 B V0 candidate bundle 独立验收

- 日期：2026-11-22
- 输入：B 通过私密渠道交付的 candidate tar.gz + E2E val JSON
- 结论：**candidate 完整性 PASS；尚未 admission / 注册 / 部署**

## 验收结果

| 检查 | 结果 |
| --- | --- |
| 归档 SHA-256 与 B 私密值 | 一致（归档 116,529,675 bytes） |
| `artifact_manifest.json` 自身 SHA-256 | 与 B 私密前缀一致 |
| manifest 内 9 个文件（权重/配置/字典/环境锁/训练元数据/pipeline） | 9/9 字节数与 SHA-256 一致 |
| 双组件权重 | detector / recognizer SHA-256 均与 manifest 一致 |
| E2E 报告 SHA-256 | 与 B 私密前缀一致 |
| E2E 报告与 manifest 交叉字段 | dataset_id、manifest SHA、pipeline_version、双权重、eval_split=val、status=completed、locked_test reads=0 全部一致 |
| `NativeAdapter` 构造 + artifact manifest 校验 | 通过；`load()` 因本机未安装 ultralytics/paddleocr 而 fail-closed（预期） |
| 模型文件总大小 | 140,478,894 bytes（约 134 MiB） |

## B 的真实 val E2E 指标（报告口径）

- val 原图 177，GT 日期区域 191，YOLO 预测 203，IoU≥0.5 匹配 186。
- 检测匹配召回 186/191 = 97.38%。
- 预测框裁剪 OCR raw-text 完全匹配 164/191 = 85.86%。
- 已匹配区域 raw-text 准确率 164/186 = 88.17%。
- 整图完全正确 140/177 = 79.10%。
- `locked_test` 图像/标注读取为 0；E2E 不包含 C 的日期语义归一化。

## 边界

- 这是 **candidate-only** 包；`deployment_approved=false`、`not_admission_evidence=true`。
- 未激活 admission policy、未注册 ModelVersion、未切换/部署。
- 仓库不保存权重、逐样本 OCR 原文、URI、完整哈希或凭据。

## 准入阈值注意

- 原建议 `max_size_bytes=104857600`（100 MiB）低于实际模型文件 140,478,894 bytes，需调整为 200 MiB（209,715,200）或经 B 确认的其他值。
- `max_ocr_cer` 仍待 B 提供明确定义的 CER；p95 待 C 在目标 CPU 上实测。
