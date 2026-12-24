# A 组答辩与报告交接（2026-12-24）

本记录更新 #25/#30 的当前事实口径，不改写历史回执，不代表课程最终定稿。

## 可直接使用的材料

- [A 三页答辩 PDF（已逐页复检）](https://github.com/DakerDack/dateloop/releases/download/data-a-train-v2-v3-20261224/DateLoop_A_defense_20261224_reviewed.pdf)：系统设计流程图、同口径 V0/Active/Random 对照、下一轮训练和当前限制。
- [A 数据交接与 AI 协作记录](README.md)，[V2/V3/冷启动私有附件](https://github.com/DakerDack/dateloop/releases/tag/data-a-train-v2-v3-20261224)。
- B 已核验 V2/V3 ZIP 外部与内部 SHA，并实际组装 5,002 / 5,014 个 train/VAL 文件：[B 组装回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8031200131)。B 已于 20:05 报告 V2 双模型训练完成，A 侧数据血缘核对见下节。V3 训练、独立 OCR 验证、统一端到端评价及最终锁定测试尚无可引用结果。固定 VAL 177 图、191 个区域；训练图 V2 1,425、V3 1,429。增量来自已复核历史 Random 对照的 8 个独立训练组，非新增真实在线反馈；两条纠正已审核但实际入训 0。

## V2 训练回执与 A 数据血缘确认（20:42）

根据 [A 冻结交接](https://github.com/DakerDack/dateloop/issues/27#issuecomment-8029061216) 与 [B 训练回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8032302722) 逐字段核对：

| 核对项 | 结果 |
|---|---|
| dataset_id | 两侧均为 `ds_01MAKQQ1B6SVJZG9M6HR3QZESM`，一致 |
| manifest SHA-256 | 两侧均为 `172d56b80a40349679c608b47d3e6ee9a30a686932cae734def2a3fded5bbcc7`，一致 |
| 训练状态 | B 报告 `v2-evolution-r01-yolo` 与 `v2-evolution-r01-ocr` 均 completed，best 权重存在且 SHA 与 metadata 匹配 |
| YOLO 训练验证指标 | precision 0.9296905968、recall 0.9476439791、mAP50 0.9843513176、mAP50–95 0.8457352338 |
| OCR 训练日志 | best epoch 30、val acc 0.9738219385、norm_edit_dis 0.9972513090；run metadata 未填充正式 metrics，尚需固定 VAL 独立预测与评价 |
| V1 Active 对照 | mAP50 0.98772、mAP50–95 0.86117；V2 分别下降约 0.34、1.54 个百分点，不宣称改善 |

**A 侧确认范围：** 仅确认 B 回执所引用的数据版本与 A 冻结记录一致，不代替 B 对私密权重与训练日志的实机核验。两个 V2 训练 run 已有 B 的完成证据；保持固定 VAL 177 图/191 区域，待 B 完成 V3 训练、独立 OCR 与统一端到端验证后再填写同口径结论。V2/V3 新增组来源、真实在线反馈入训 0 及锁定测试未读取的边界不变。现有三页 A 答辩 PDF 保留原生成时点，后续进展以本节为准；最终报告由 B 汇总。

## 当前验收边界（#25）

| 项目 | 当前证据 |
|---|---|
| 真实 native 识别、错误反馈转 LS、人审、切 V1、回滚 V0 | 单次连续演示 PASS；最终 active V0，[C 连续回执](https://github.com/DakerDack/dateloop/blob/12bccc2ccacb13637febd25d58df7feef7e3037c/docs/evidence/IT-64/continuous_demo_receipt.json) |
| 同一轮冷重启与故障恢复、正确反馈落库且不创建 LS | 上述回执未覆盖，不能写成整体 P0 PASS |
| V1 冻结与注册 | 已完成独立回执；本地 native 可演示，不再写成“仅 Mock”或“V1 未冻结”。Docker 默认 Mock 仍是限制 |
| 模型端到端对照 | B 同一 VAL V0/Active/Random 原文准确区域 164/169/159（191 GT），正确整图 140/143/137（177）；Active vs V0、Active vs Random 的逐图 McNemar p=0.677639、0.237885，均不显著。参见 [B 实验回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8030094278) |
| C 独立重放与轻量化 | C native 170/191、144/177，与 B 配对实现不同，不能替换 B 数字。ONNX detector 单独更快、体积更大、全链路更慢；是负结果，不宣称模型压缩胜利。[C 实测回执](https://github.com/DakerDack/dateloop/issues/29#issuecomment-8029442024) |
| G2 / 冷启动训练结果 | 24 图角色包、10/50 图子集已就绪；真人计时 0，冷启动训练结果待 B；不能填估计值 |
| 最终报告与锁定测试 | 待 B 统一汇总；仅在 VAL 冻结模型、阈值、协议后进行一次正式 locked_test，不据测试回调参数 |

PDF SHA-256: `b4c58f750b5c34cd195295b7f74fcc514672ecb4f8a0d2cb876413baa350f32e`（上传后重新下载，字节哈希一致）。

PDF 为辅助答辩材料（非最终课程报告）。使用已有真实汇总和脱敏图表，无原图、私密权重、凭据或锁定测试图像。源脚本与 PDF 分开，Codex 协助布局和校核，所有结论仍由组员核实。