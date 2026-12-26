# 训练运行与配置摘要

本文件汇总已在 GitHub Issue #28 留存的真实训练回执。完整 run_metadata、配置快照、权重与训练日志保存在受控 Cloud Studio 私有目录；本文件不复制私有路径、权重或逐样本数据。

## 1. 训练完成状态

| 版本 | YOLO | PaddleOCR | 数据版本 | 训练状态 |
|---|---|---|---|---|
| V0 | 完成 | 完成 | V0 frozen baseline | completed |
| V1 Active | 完成 | 完成 | V1 Active | completed |
| V1 Random | 完成 | 完成 | V1 Random comparison arm | completed |
| V2 | 完成 | 完成 | ds_01MAKQQ1B6SVJZG9M6HR3QZESM | completed；权重 SHA 与 metadata 匹配 |
| V3 | 完成 | 完成 | ds_01MAKR1KY7SFDXAK71V7EX26CP | completed；V3 初始化链路指向 V2 best 权重 |

四代模型的权重、run metadata、OCR resolved config、训练 manifest SHA 均通过真实工件预检；V2/V3 的训练 manifest SHA 与 A 冻结值匹配。V3 的 YOLO 初始权重指向 V2 best.pt；V3 OCR pretrained weights SHA 与 V2 best_accuracy.pdparams 匹配。

## 2. 已确认的历史训练参数

V0、V1 Active、V1 Random 的 YOLO 训练 YAML 参数一致：
- seed=42
- epochs=50
- patience=15
- imgsz=640
- batch=8
- workers=2
- device=0（当时训练运行环境）

V0、V1 Active、V1 Random 的 OCR resolved_config 参数一致：
- epochs=30
- seed=42
- batch_size=8
- workers=2
- Train dataset=MultiScaleDataSet

**注意：**上述参数由 B 在 2026-12-24 对 V0/V1 Active/V1 Random 的真实 YAML/config_snapshot 核对得到。V2/V3 的完整实际配置应以各自私有 run_metadata/resolved_config 为准；在把上述参数外推到 V2/V3 前，应使用 PR #35 的 build_course_ledger.py 对真实 metadata 再核对。不能仅因草稿配置复制了 V1 就声称所有字段完全一致。

## 3. V2/V3 训练指标

V2 YOLO：
- Precision 0.9296905968
- Recall 0.9476439791
- mAP50 0.9843513176
- mAP50-95 0.8457352338

V2 OCR 训练日志：
- best_epoch=30
- val acc=0.9738219385
- norm_edit_dis=0.9972513090
- fps=171.26
- 该训练日志指标不是最终独立 OCR 报告；正式 GT-crop VAL 见下方。

V3 YOLO：
- Precision 0.9519978398
- Recall 0.9685863874
- mAP50 0.9859276901
- mAP50-95 0.8439652597

V2 OCR 独立 VAL：
- 191 samples
- exact match 183/191 = 95.81%
- CER 0.00542888165
- 10 character errors / 1,842 reference characters

V3 OCR 独立 VAL：
- 191 samples
- exact match 186/191 = 97.38%
- CER 0.002714440825
- 5 character errors / 1,842 reference characters

V3 相比 V2 的 OCR CER 和字符错误数下降 50%；但该区域级 GT-crop OCR 指标不等于端到端整图结果。

## 4. 训练环境与评估环境

训练环境的历史预检记录：
- Cloud Studio Tesla T4 15 GiB，CUDA 可用。
- YOLO 专用环境：PyTorch 2.11.0+cu128、Ultralytics 8.4.198。
- OCR 环境：PaddleOCR 3.2.0，GPU build=True。
- PaddleOCR 固定源码 commit：b03f46425e8ff4442b268ce449e3eef758146cd4。

四代最终统一 E2E VAL 运行时使用 Tesla V100 CC 7.0。当前 YOLO PyTorch CUDA build 不支持 CC 7.0，因此四代 detector 统一 CPU；PaddleOCR GPU kernel smoke PASS，OCR 使用 GPU。不要把训练时 T4 与最终 E2E 评估时 V100 写成同一次运行环境。

## 5. 尚未随素材包公开的训练工件

为避免泄露权重、原图或逐样本预测，本仓库素材包只保存聚合指标、版本 SHA 和报告 SHA。以下工件仍在私有 Cloud Studio 受控目录：
- 四代 run_metadata.json、resolved_config.yml 和训练日志；
- YOLO/PaddleOCR best 权重；
- 完整逐代 E2E JSON（含逐样本 rows）；
- 训练曲线图/原始训练输出。

如教师要求训练曲线截图或完整训练配置，应由 B 从 Cloud Studio 导出脱敏曲线/参数表，确认不含私密路径、样本 ID、原始图片和权重，再补入 docs/evidence/sprint-20261224/B/。目前本素材包不伪造训练曲线，也不声称这些图已上传。

## 6. 来源

- [B 训练参数核对与环境记录](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8028952310)（2026-12-24 09:58 的参数确认评论）
- [B V2 训练完成](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8032302722)
- [B V3 训练完成](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8033664249)
- [B V2/V3 OCR 独立 VAL](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8033730232)
- [PR #35 账本与复现入口](https://github.com/DakerDack/dateloop/pull/35)

## 6. 冷启动 R05 匹配更新预算 YOLO pilot（2026-12-26）

R05 的真实训练与运行时审计均 PASS，且已由 A 独立复核固定证据。实验只使用合法 train+VAL 视图，locked_test 读取 0。

- 数据版本：`ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8`；manifest SHA-256：`0c164ca989a7ea437145dc7833d64154545c4d8b89d375c38cf81c4472b52602`。
- 初始 YOLO 权重 SHA-256：`f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36`；seed=42；imgsz=640；batch=5；accumulate=1。
- 两组均在冻结 VAL（177 图/191 区域）评估；每组 210 次实际优化器更新、1,050 个名义训练图像实例。
- 10 图：105 epochs × 2 batches/epoch；Precision 0.695188，Recall 0.439791，mAP50 0.521220，mAP50-95 0.281493。
- 50 图：21 epochs × 10 batches/epoch；Precision 0.720405，Recall 0.539605，mAP50 0.634153，mAP50-95 0.404922。
- 50 图相对 10 图：Precision +2.52 pp、Recall +9.98 pp、mAP50 +11.29 pp、mAP50-95 +12.34 pp。
- 两组 optimizer_step_count、optimizer_step_call_count 和 batch_end_events 均为 210；未观察到 AMP 跳步。训练代码 commit：`6a136575e8375a35a801b75a01e1b9548f0b8b3d`。
- 证据：[R05 固定结果](https://github.com/DakerDack/dateloop/blob/f7b9962eb77b57f5f24b7ac048653918a45bd733/docs/evidence/coldstart_r05_matched_steps_results_20261226.md)；[PR #39](https://github.com/DakerDack/dateloop/pull/39)。

解释边界：单种子、YOLO 检测器、VAL-only pilot；不包含 OCR/E2E，不是正式 locked_test；匹配更新数与名义图像实例不等于严格等 FLOPs。R04 固定 epoch 实验更新预算不一致，只作为历史背景，不与 R05 混作同预算比较。
