# IT-64 Issue #29：轻量化 + 历史重放 + 连续 native 演示

- 日期：2026-12-24
- 结论：`native_demo=PASS | lightweight=PARTIAL | replay=PASS`
- 范围：仅使用现有 V0/V1、现有 native 系统；未读 locked_test；未训练新模型。

## 1. 轻量化实验（PARTIAL，无压缩收益）

对象：V1 detector `best.pt` → ONNX（opset 12, imgsz 640, dynamic=False, CPU）；OCR 保持原样。

| 指标 | Baseline（V1 native / B 聚合） | ONNX | 变化 |
|---|---|---|---|
| mAP50 | 0.98772 | 0.97881 | -0.00891 |
| mAP50:95 | 0.86117 | 0.85593 | -0.00524 |
| E2E raw exact（191 GT） | B 169；C 独立重放 170 | **169** | 相对 C 重放 -1 区域 |
| 严格整图正确（177） | B 143；C 重放 144 | **143** | 相对 C 重放 -1 图 |
| Detector 体积 | 6,485,098 B | **12,746,187 B** | **+96.5%** |
| 模型目录总体积 | 140,500,937 B | **146,762,026 B** | **+4.46%** |
| Detector 时延（CPU, 30 frames, warmup 5） | p50 141.8 / p95 164.1 ms | p50 **36.5** / p95 **55.9** ms | 更快 |
| 全链路时延（177 图，含 OCR） | p50 689.6 / p95 1336.6 ms | p50 745.8 / p95 1546.3 ms | 本次未变快 |

结论：ONNX detector 单独推理更快，但体积更大、mAP/E2E 略降、全链路未更快；**不称为压缩/轻量化胜利**，故 lightweight=PARTIAL。证据：`lightweight_report.json`。

## 2. 历史 V1 重放（PASS）

- Model：`mdl_08DDEGSSG1AW2J9WHCX443VFAJ`（registered，V1）
- Dataset：`ds_01M85SK7S187B6B4PNNRJG722S`（frozen=true）
- config_hash：`sha256:da5c5f102259…`
- git_commit：`eb5785f7192f…`
- 权重 SHA：detector `d2251653…`、recognizer `7b84aecb…`
- VAL：V0 frozen val 177 图 / 191 GT；manifest SHA `0c164ca9…`
- 命令：`E:/anaconda/envs/dateloop-native/python.exe eval_val_replay.py --mode native --out native_v1_replay.json`
- 结果：匹配 188/191；raw exact **170/191（89.01%）**；严格整图正确 144/177。
- 与 B 聚合（169/191、143/177）差 1 区域/1 图，来自 C 独立贪心 IoU 配对/原文比较实现；不改变权重，不宣称 B 结果错误。ONNX 重放恰好 169/191、143/177。
- locked_test 未读。证据：`replay_report.json`。

## 3. 单次连续 native 演示（PASS）

同一 native API（8090，active V0）+ worker + Label Studio 连续执行：

1. 上传真实图片 → predict `simulated=false`，OCR `4.09.2022`；
2. 提交错误反馈（`missing_character`，corrected `04.09.2022`）→ `converted`；
3. LS task `19`，创建 review/correct annotation `3`；
4. switch V1 → predict `simulated=false`，model/deployment 为 V1；
5. rollback V0 → predict `simulated=false`，恢复 V0。

最终 active V0；locked_test 读取 0。证据：`continuous_demo_receipt.json`；UI 截图见 `docs/evidence/IT-63/`。

## 截图与系统事实

- UI 截图：`docs/evidence/IT-63/final-demo-v0.png`、`final-demo-v1.png`、`final-demo-v0-after.png`（商品图已模糊）。
- 系统：FastAPI native（8090）、Gradio（7861）、Docker worker/Label Studio/PG/MinIO；默认 admission policy 仍 draft；演示使用 demo-active 副本。

## AI 使用说明

使用 Claude Code/Codex 辅助执行 ONNX 导出、CPU 评测、VAL 重放脚本与连续演示脚本；所有结果均在 C 本机实际运行，脚本输出与 JSON 留档，未使用估算值或 Mock 代替真实推理。
