# 轻量化、历史重放与实验环境素材

## 1. ONNX 轻量化真实对照

实验对象：V1 detector best.pt 导出 ONNX，opset 12、imgsz 640、dynamic=false、CPU；OCR 模型保持不变。相同 V0 frozen VAL 177 图/191 GT。

| 指标 | V1 native baseline | V1 detector ONNX | 变化 |
|---|---:|---:|---:|
| mAP50 | 0.98772 | 0.97881 | -0.00891 |
| mAP50-95 | 0.86117 | 0.85593 | -0.00524 |
| Detector 文件大小 | 6,485,098 B | 12,746,187 B | +96.5% |
| 模型目录总大小 | 140,500,937 B | 146,762,026 B | +4.46% |
| Detector CPU p50 | 141.8 ms | 36.5 ms | 更快 |
| Detector CPU p95 | 164.1 ms | 55.9 ms | 更快 |
| 全链路 CPU p50（含 OCR） | 689.6 ms | 745.8 ms | 更慢 |
| 全链路 CPU p95（含 OCR） | 1,336.6 ms | 1,546.3 ms | 更慢 |

Detector 基准：30 frames，warmup 5；全链路：177 张图，包含 OCR。

结论：ONNX 只让单独 detector 推理变快，但 detector 文件体积增加、模型目录总体积增加、mAP 略降、全链路 p50/p95 变慢。因此只能写成一次真实但无整体收益的轻量化尝试，不能写“成功压缩模型”或“整体加速”。

## 2. V1 历史模型重放（C 独立执行）

- Model ID：mdl_08DDEGSSG1AW2J9WHCX443VFAJ
- Dataset ID：ds_01M85SK7S187B6B4PNNRJG722S
- config_hash：sha256:da5c5f102259…（完整值在 IT-64/replay_report.json）
- training/evaluation code commit：eb5785f7192fcc9f9841524903a40032ae2f4113
- Detector 权重 SHA 前缀：d2251653；recognizer 权重 SHA 前缀：7b84aecb
- VAL：177 图、191 GT；V0 frozen VAL manifest SHA 前缀 0c164ca9
- 命令：eval_val_replay.py --mode native
- C 独立重放结果：matched 188/191；raw exact 170/191（89.01%）；严格整图 144/177。
- B 的统一 E2E 聚合：169/191、143/177。两者相差 1 区域/1 图，来自独立实现的 IoU 配对/原文比较细节；不是权重变化，也不能把 C 的数值替换为 B 的四代统一比较值。
- locked_test 未读。

## 3. 环境与硬件口径

训练与四代统一 VAL：
- YOLO 专用环境：PyTorch 2.11.0+cu128，Ultralytics 8.4.198。
- OCR 环境：PaddleOCR 3.2.0，CUDA build=True。
- PaddleOCR 固定源码 commit：b03f46425e8ff4442b268ce449e3eef758146cd4。
- Cloud Studio GPU：Tesla V100 CC 7.0。当前 YOLO PyTorch CUDA build 不包含 CC 7.0 kernels，因此四代 E2E 的 YOLO 统一用 CPU；Paddle GPU kernel smoke 成功，OCR 用 GPU。
- 不要把训练时历史 Tesla T4 环境与最终四代评估时 Tesla V100 环境混为一谈。

## 4. 冷启动实验状态

A 已冻结并提供 10 图/12 区域、50 图/56 区域的嵌套训练视图；PR #35 增加严格预检和真实双模型训练配置生成入口。默认运行只做 preflight，不训练；只有显式 --execute 才会启动真实训练。当前没有 10/50 图模型的训练指标，不能画性能曲线或宣称冷启动性能。

## 5. 可复现入口

- [PR #35 代码补全](https://github.com/DakerDack/dateloop/pull/35)
- scripts/model_evolution/summarize_four_gen_val.py：从真实私有报告生成脱敏错误类别/配对统计。
- scripts/model_evolution/build_course_ledger.py：从实际 metadata、manifest、E2E report 生成 V0–V3 账本。
- scripts/model_evolution/prepare_cold_start_10_50.py：验证 A 冻结源 ZIP、V0 train/VAL 身份并准备冷启动配置。
- scripts/package_course_source.py：从干净 Git commit 生成不含私密数据/权重/凭据的源码包。
- docs/course_code_completion_20261226.md：真实执行命令和路径占位符说明。

注意：PR #35 当前为开放 PR；不要把其代码视为已合并 main。