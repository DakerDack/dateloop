# 数据版本、来源与血缘素材

本文件只整理可核验的数据事实，不构成报告正文。

## 1. V0 冻结基线

- Dataset ID：ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8
- 完整 frozen manifest SHA-256：0c164ca989a7ea437145dc7833d64154545c4d8b89d375c38cf81c4472b52602
- frozen：true；split policy：group-aware-8-1-1-v1
- 总图像：1,767
- train：1,413 图、1,357 distinct groups、1,591 OCR 路径
- val：177 图、177 distinct groups、191 OCR 路径/GT 区域
- locked_test：177 图、177 distinct groups、195 OCR 路径（这是元数据路径条目数，不应直接写成“195 个 GT 区域”）
- candidate_pool：0

A 的封存测试元数据交接记录 locked_test list SHA-256 为 0d1eb050b299376e565fe8a93140dbe8ade01453708119fe001e598778168189。该清单只作为身份/分组元数据证据；未开放测试对象。

## 2. V1 Active 与 V1 Random

V1 Active：
- Dataset ID：ds_01M85SK7S187B6B4PNNRJG722S
- parent：V0
- 训练组增量：8 个组、8 张图、9 个日期区域
- run metadata 中使用的 derived training manifest SHA-256：2176dd69249a43150e753008b4a1ec00a23fabffd41e504e533e6f5ef24ffa2e
- 注意：该 derived_train_manifest 是紧凑 provenance envelope（rows=0），不是完整逐样本 manifest；报告中应称为训练来源/血缘摘要哈希，不应误称为完整逐样本 manifest。

V1 Random：
- 是与 V1 Active 配对的探索性对照臂，不等同一个新的正式 DatasetVersion。
- 使用相同预算的 8 张图、9 个区域。
- 两臂的反馈权重项 feedback_score=0，实际策略是 uncertainty + diversity 代理信号，不是从真实线上反馈选样。

## 3. V2 数据版本

- Dataset ID：ds_01MAKQQ1B6SVJZG9M6HR3QZESM
- parent：V1 Active（ds_01M85SK7S187B6B4PNNRJG722S）
- manifest SHA-256：172d56b80a40349679c608b47d3e6ee9a30a686932cae734def2a3fded5bbcc7
- 私密增量 ZIP SHA-256：54adad2f9f2d04529f849226df48ef036e7200ed01a9f5a7e4d02798c186d89a
- 新增：4 个独立训练组、4 张图、5 个日期区域
- 训练视图：1,425 图、1,605 日期区域/OCR 训练项
- 固定 VAL：177 图、191 区域
- 数据来源：V1 Random 对照中已由 A 标注、C 独立复核的 Commons 图片；不是新增真实线上反馈。
- online_feedback：0
- split_check：PASS；新增组与父版交集 0；locked_test 对象读取 0。

## 4. V3 数据版本

- Dataset ID：ds_01MAKR1KY7SFDXAK71V7EX26CP
- parent：V2（ds_01MAKQQ1B6SVJZG9M6HR3QZESM）
- manifest SHA-256：eae370e69037010c192a2e9145c221147bc70a6e646ae0bc8656e6b18c26ef6e
- 私密增量 ZIP SHA-256：52a010a5e5494e6781edfa5bdebd970b64d59d13810682aa39b9711f855b6ecc
- 新增：4 个独立训练组、4 张图、4 个日期区域
- 训练视图：1,429 图、1,609 日期区域/OCR 训练项
- 固定 VAL：177 图、191 区域
- 数据来源：V1 Random 对照中另外 4 个已由 A 标注、C 独立复核的 Commons 组，与 V2 新增组互斥。
- online_feedback：0
- split_check：PASS；新增组与父版交集 0；locked_test 对象读取 0。

## 5. 冷启动 10/50 图视图与 R05 真实训练

- 来源：V0 正式 train 与 Products-Real 原始 train 的交集；A 记录来源为 KIST ExpDate Products-Real，许可 CC BY 4.0。
- 抽样：按 group_id 排序后以 seed=42 抽取 50 个独立组，前 10 个组组成嵌套子集；每组保留审核编号最小的一张图。
- 10 图视图：10 张 train 图、12 个日期区域；50 图视图：50 张 train 图、56 个日期区域。
- 两视图共用固定 VAL：177 图、191 区域。
- 私密 train-only ZIP SHA-256：712430535d83ee9e0f808c0d003ab0fd0467a99ac34fa84e9d6c80d359f37cbb；V0 父 manifest SHA-256：0c164ca989a7ea437145dc7833d64154545c4d8b89d375c38cf81c4472b52602。
- R05 已完成真实 YOLO 训练：两组均 seed=42、imgsz=640、batch=5、accumulate=1，每组 210 次实际 optimizer updates、1,050 个名义训练图像实例。10 图 mAP50/mAP50-95=0.521220/0.281493；50 图=0.634153/0.404922。Precision/Recall 分别为 0.695188/0.439791 与 0.720405/0.539605。
- A 已独立复核 81 项归档、训练成员摘要、配置/权重摘要、更新计数和 canonical VAL 指标；结果为单种子 YOLO 检测 VAL pilot，不含 OCR/E2E，不是 locked_test，且不等于严格等 FLOPs。
- PR #35 提供原始 A ZIP 身份绑定、train/VAL 成员校验与配置生成入口；R05 固定结果和协议见 [证据记录](https://github.com/DakerDack/dateloop/blob/f7b9962eb77b57f5f24b7ac048653918a45bd733/docs/evidence/coldstart_r05_matched_steps_results_20261226.md) 与 [PR #39](https://github.com/DakerDack/dateloop/pull/39)。

## 6. 真实反馈审核结果

C 的 API/UI 有两条真实纠正事件，A 已审核并保留记录；但缺少足以安全入训的原图字节、完整区域坐标、来源许可与分组证据。两条事件均暂缓进入训练集。因此：
- 实际在线反馈入训数：0
- V2/V3 新增数据不是线上反馈，而是历史 V1 Random 对照组的人工标注与复核数据。
- 系统能将错误反馈回流到 Label Studio，不代表该反馈已经进入 DatasetVersion 或触发重训。

## 7. 可追溯来源

- [V2 冻结交接](https://github.com/DakerDack/dateloop/issues/27#issuecomment-8029061216)
- [V3/冷启动交接](https://github.com/DakerDack/dateloop/issues/27#issuecomment-8029129366)
- [A 数据交接说明（PR #31 分支）](https://github.com/DakerDack/dateloop/blob/feat/a-v2-v3-trainval-handoff/docs/evidence/sprint-20261224/A/README.md)
- [A 答辩事实交接（PR #31 分支）](https://github.com/DakerDack/dateloop/blob/feat/a-v2-v3-trainval-handoff/docs/evidence/sprint-20261224/A/DEFENSE_HANDOFF.md)
- [A 封存测试元数据交接（PR #31 分支）](https://github.com/DakerDack/dateloop/blob/feat/a-v2-v3-trainval-handoff/docs/evidence/sprint-20261224/A/LOCKED_TEST_METADATA_HANDOFF_20261224.md)
- [B 四代训练与 VAL 记录](https://github.com/DakerDack/dateloop/issues/28)
- [数据组装脚本 PR #31](https://github.com/DakerDack/dateloop/pull/31)

表格化版本见同目录 dataset_versions.csv。