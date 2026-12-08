# IT-27 NativeAdapter 真实 load/predict（CPU 基线）

- 日期：2026-11-22
- 环境：Windows CPU，conda `dateloop-native`（Python 3.11.18）
- 依赖：torch 2.11.0+cpu、ultralytics 8.4.198、paddlepaddle 3.2.0、PaddleOCR 源码固定 commit `b03f464`
- 输入：B 私密交付的 candidate bundle + 正式 val 的一张图像
- 结论：**真实 load/predict 通过；不是 admission 或部署证据**

## 结果

| 检查 | 结果 |
| --- | --- |
| `NativeAdapter.load()` | 成功，`ultralytics` + `paddle` + B `real_backends.py` + PaddleOCR 源码全部加载 |
| `NativeAdapter.predict()` | 1 个日期框、1 条 OCR，`simulated=false` |
| C 侧日期解析 | 成功；`normalized_date` 与 B 该样本报告 `exact=true` 一致 |
| CPU 延迟（warmup 5，30 次） | p50 482.93 ms，p95 523.28 ms |
| candidate 模型文件 | 140,478,894 bytes（约 134 MiB） |
| 失败语义 | 缺运行时/源码/权重/版本时仍 fail-closed，不回退 Mock |

## 运行时搭建要点

- 独立 conda env，不污染 API/worker venv。
- 安装 CPU torch/ultralytics/paddlepaddle，并下载固定 commit 的 PaddleOCR 源码（需 `ppocr/modeling/architectures`）。
- Windows 上先 `import torch` 再加载 OpenCV/Albumentations，避免 `shm.dll` DLL 冲突。
- B 的 `pipeline/` 与 `artifact_manifest.json` 从 candidate 包读取；C 不重写前后处理。

## 边界

- 这是单张正式 val 图；未做完整 177 张 C-side 复评，也未激活 admission policy。
- B 的真实 E2E 报告已通过哈希验签；C 侧全量 val 与 AdmissionReport 仍是下一步。
- 本目录不含权重、原图、逐样本原文、URI 或完整哈希。
