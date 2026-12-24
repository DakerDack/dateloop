# A 组答辩与报告交接（2026-12-24）

本记录更新 #25/#30 的当前事实口径，不改写历史回执，不代表课程最终定稿。

## 可直接使用的材料

- [A 三页答辩 PDF（已逐页复检）](https://github.com/DakerDack/dateloop/releases/download/data-a-train-v2-v3-20261224/DateLoop_A_defense_20261224_reviewed.pdf)：系统设计流程图、同口径 V0/Active/Random 对照、下一轮训练和当前限制。
- [A 数据交接与 AI 协作记录](README.md)，[V2/V3/冷启动私有附件](https://github.com/DakerDack/dateloop/releases/tag/data-a-train-v2-v3-20261224)。
- B 已核验 V2/V3 ZIP 外部与内部 SHA，并实际组装 5,002 / 5,014 个 train/VAL 文件：[B 组装回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8031200131)。B 已于 20:05 报告 V2 双模型训练完成，A 侧数据血缘核对见下节。随后 B 完成 V3 训练、独立 OCR 与共同端到端 VAL；参见下方 22:06 更新。最终锁定测试仍待完成。固定 VAL 177 图、191 个区域；训练图 V2 1,425、V3 1,429。增量来自已复核历史 Random 对照的 8 个独立训练组，非新增真实在线反馈；两条纠正已审核但实际入训 0。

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

**A 侧确认范围：** 仅确认 B 回执所引用的数据版本与 A 冻结记录一致，不代替 B 对私密权重与训练日志的实机核验。两个 V2 训练 run 已有 B 的完成证据；保持固定 VAL 177 图/191 区域，待 B 完成 V3 训练、独立 OCR 与统一端到端验证后再填写同口径结论。V2/V3 新增组来源、真实在线反馈入训 0 及锁定测试未读取的边界不变。现有三页 A 答辩 PDF 保留原生成时点，后续进展以 22:06 更新为准；最终报告由 B 汇总。

## V3 与四代统一 VAL：A 数据交付核对（22:06）

B 已报告 [V3 双模型训练完成](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8033664249)。A 冻结记录与 B 回执中的 V3 dataset_id `ds_01MAKR1KY7SFDXAK71V7EX26CP`、manifest SHA-256 `eae370e69037010c192a2e9145c221147bc70a6e646ae0bc8656e6b18c26ef6e` 完全一致；B 核对了 V2 初始化权重链路。B 的 [全量 VAL 等价校验](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8034516156) 证实 V0/V2/V3 177 个 VAL sample_id、图像与标注 SHA、URI 全部相同（缺失/新增/不匹配均为 0）。A 仅交叉核对 GitHub 回执，不代替 B 实机权重核验。

B 已完成 [独立 OCR VAL](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8033730232)：V2 183/191（95.81%），CER 0.00542888165（10/1842 字符错误）；V3 186/191（97.38%），CER 0.002714440825（5/1842）。V3 的独立 OCR 指标改善，但不等于端到端成绩改善，也不能证明增量样本的因果优势。

[B 四代统一真实 E2E VAL 回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8035372417) 与 [汇总工件校验](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8035431031)：均采用 V0 Gate1 固定 177 图/191 GT、IoU=.50、det_conf=.25、imgsz=640、crop_padding=0、pipeline `b-raw-date-pipeline-v0.1`。

| 版本 | 匹配区域 /191 | E2E 原文精确 /191 | 完全正确整图 /177 |
|---|---:|---:|---:|
| V0 | 186 | 164（85.86%） | 140（79.10%） |
| V1 Active | 188 | 169（88.48%） | 143（80.79%） |
| V2 | 188 | 167（87.43%） | 133（75.14%） |
| V3 | 187 | 166（86.91%） | 135（76.27%） |

**截至此回执，V1 Active 在共同 VAL 的两个端到端准确性指标均最佳。** V2/V3 并非每轮单调提升；四代评估全部完成，最终候选冻结、锁定测试及课程报告仍由 B 负责。B 回执中 locked_test object reads=0；A 不访问锁定测试对象。真实在线反馈入训数仍为 0，G2 真人计时未实测，冷启动训练未见新结果。历史三页 PDF 保留原快照，以本索引的最新事实为准。

## C 最终复合演示与 UI 验收更新（22:36）

已核对 [C #25 回执](https://github.com/DakerDack/dateloop/issues/25#issuecomment-8036238417) 与固定提交的 [IT-65 实机 JSON](https://github.com/DakerDack/dateloop/blob/099c6801ec6a39bcf8fab2c1a16293772bea1e00/docs/evidence/IT-65/composite_demo_receipt.json)。C 报告在同一 native API/worker/Label Studio 演示中：正确反馈 confirmed、无 LS task（确认数 7→8）；错误反馈 converted、已人工复核；V0→V1→V0 三次真实预测；非法模型切换 HTTP 503 且 active 指针不变；冷重启后仍为 V0、readiness=native:ok、模拟=false。最终 V0，locked_test 对象读取 0。此前的 IT-64 未覆盖正确反馈/冷重启，现由 IT-65 补齐；A 仅核对已存回执，不声称另一次实机复演。

main `afc109819dd5253b11c1b768b41c5306ae455aa9` 两项 Actions 均 completed/success：[CI](https://github.com/DakerDack/dateloop/actions/runs/51604804733)、[B loader-smoke preflight](https://github.com/DakerDack/dateloop/actions/runs/51604804705)。C 更新 README/页面说明并复核 [换图清除旧 snapshot 回归测试](https://github.com/DakerDack/dateloop/blob/afc109819dd5253b11c1b768b41c5306ae455aa9/tests/unit/test_web_snapshot_reset.py)（2 项；默认 Docker Mock 与准入 draft 限制保留）。复合演示与该具体 UX 修复可记 PASS，不将 CI 当作额外真实演示，也不推及尚未证明的所有 P0/P1 指标。锁定测试仍等待 B/C 专用 runner 等门禁，A 已交 [冻结元数据](LOCKED_TEST_METADATA_HANDOFF_20261224.md) 并在 [#28 同步条件授权](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8036400002)，未解封。最终报告仍待 B 统一汇总。

## 当前验收边界（#25）

| 项目 | 当前证据 |
|---|---|
| 真实 native 识别、错误反馈转 LS、人审、切 V1、回滚 V0 | 单次连续演示 PASS；最终 active V0，[C 连续回执](https://github.com/DakerDack/dateloop/blob/12bccc2ccacb13637febd25d58df7feef7e3037c/docs/evidence/IT-64/continuous_demo_receipt.json) |
| 同一轮正确反馈不建 LS、无效切换 fail-closed、冷重启恢复 V0 | IT-65 复合演示回执 PASS，见 22:36 更新；不把未覆盖的其他 P0 项标 PASS |
| V1 冻结与注册 | 已完成独立回执；本地 native 可演示，不再写成“仅 Mock”或“V1 未冻结”。Docker 默认 Mock 仍是限制 |
| 模型端到端对照 | 历史配对实验 B 同一 VAL V0/Active/Random 原文准确区域 164/169/159（191 GT），正确整图 140/143/137（177）；Active vs V0、Active vs Random 的逐图 McNemar p=0.677639、0.237885，均不显著。参见 [B 实验回执](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8030094278)。四代统一 VAL 见 22:06 更新，V1 最佳 |
| C 独立重放与轻量化 | C native 170/191、144/177，与 B 配对实现不同，不能替换 B 数字。ONNX detector 单独更快、体积更大、全链路更慢；是负结果，不宣称模型压缩胜利。[C 实测回执](https://github.com/DakerDack/dateloop/issues/29#issuecomment-8029442024) |
| G2 / 冷启动训练结果 | 24 图角色包、10/50 图子集已就绪；真人计时 0，冷启动训练结果待 B；不能填估计值 |
| 最终报告与锁定测试 | V1 Active 已冻结为唯一候选；A 已交数据元信息与有条件授权；仍须验证专用 runner、安全通道及读取审计，未解封。待 B 统一报告 |

PDF SHA-256: `b4c58f750b5c34cd195295b7f74fcc514672ecb4f8a0d2cb876413baa350f32e`（上传后重新下载，字节哈希一致）。

PDF 为辅助答辩材料（非最终课程报告）。使用已有真实汇总和脱敏图表，无原图、私密权重、凭据或锁定测试图像。源脚本与 PDF 分开，Codex 协助布局和校核，所有结论仍由组员核实。