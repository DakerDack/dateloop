# DateLoop B：V1 离线对照实验启动前协议（草案，未冻结）

> 状态：**draft / pre-registration proposal**。此文不是已经批准的标注预算、正式 V1 训练记录或生产反馈实验。2026-11-22，B V0 正式 VAL 已训练、独立复核和错误分析完成；C 已报告 native 全量 VAL、准入和切换/回滚通过。下一步是独立来源的 offline-only V1 选样试点。

## 已核实的前置条件

- A 在 Issue #5 报告已从有明确许可的公开包装照片筛出 **19 个独立来源组**，其中首批 8 组已完成候选读取器试点；A 尚未宣布正式候选池/标注预算冻结或私密完整交付至 B。
- C 已确认没有真实生产反馈导出。离线候选的 **`feedback_source=offline`、`feedback_score=0`**；不得宣称已验证“用户反馈驱动的主动学习收益”。
- B V0 模型、`dataset_id`、manifest SHA、detector/OCR 训练元数据和 val-only 评测证据已冻结。**不接触 locked_test 训练或调参**。

## 建议的最小试验规模（待用户及 A 的人力确认）

- 若最终经过许可、去重、blocked-group 过滤后至少保留 **16 个独立 group**，建议正式离线试点采用主动选样组 **8 个 group、每组选 1 张图片**，随机对照 **8 个 group、每组选 1 张图片**。两臂组互斥，合计 **16 张独立来源图片**。如标注成本存在差异，必须记录实际用时并保持两臂预算公平；不要把多图来源组偷偷当作一张。
- 如果满足条件的独立组不足 16，**停止**正式 8+8；允许在明确标注 `smoke_only` 的小规模子集演练读取/特征，不把 smoke 当成正式对照。
- 模型比较须使用相同的 V0 初始化模型、训练参数、轮次数、标注规范和固定评测口径。真实训练与结果都尚未发生；不得预填增益数字。

## 必须先经 A 私密交接 / B 复核的材料

1. 候选池文件 `pool.jsonl`，每行必备 `sample_id`、`group_id`、`split=pool`、相对 `image_path`；实际图片在 B 私有工作区可读，不发布 GitHub。
2. 图片来源、作者、许可条款、许可归属链接、照片 SHA-256、原始分组依据与日期可见性审核；对正式 V0 所有 train/val/locked_test 的 exact/pHash 去重结果；无已知类别泄漏。
3. `blocked_groups.json`（合法 group_id 的 JSON 数组），包含已知禁用/训练/已使用来源组；候选池与 blocked-group 的 SHA 以及 A、B 双方审核日期。
4. 统一的标注规则、必要的独立审核与真实人工时间记录方式，标注前冻结分组与随机 seed。
5. A 先交 8 组作为私密读取/特征抽取 smoke；仅当最终 A/B 确认正式许可、来源和预算后，冻结 ≥16 组的完整正式版本。

## B 端选样设计与代码限制

- 现有入口：`scripts/model_evolution/extract_pool_features.py`（真 YOLO V0 权重提特征，需实际 GPU 和图像），然后 `scripts/model_evolution/select_v1.py`。正式特征提取需要 `--protocol` 已冻结，并且提供 **逐 sample_id 的明确零反馈分** `--feedback`；不能用 `--smoke` 冒充正式。
- 修复前的 `select_pair()` 从同一完整 pool 分别选主动和随机组，可能跨臂重叠。B 在分支 `feat/b-loader-smoke-preflight` 改为**先按不确定性+多样性主动选取预算数，再从未被主动组占用的 eligible 来源组以 seed=42 进行随机对照**，并强制 `eligible_groups >= 2 * budget`。输出中会显式记录 `arm_disjoint_policy=active_first_random_on_remaining_groups`。
- 该分配方式保证**跨臂没有来源组重叠**和可复现，但随机组来自主动组之外的剩余候选，属于**条件随机对照**，并不是基于统一随机分配的无偏因果对照。可以作为课程离线探索性选样基线，不应据此宣称主动学习的因果增益或统计显著性。如果需严格因果比较，应事前扩充候选池并登记更强的实验设计。
- 评分实现权重 `uncertainty=0.5, feedback=0.2, diversity=0.3`。在离线试点 `feedback_score=0`，该 0.2 项无实际作用，因此应诚实地称为**不确定性/多样性 vs 条件随机**，不能把报告命名为“真实反馈主导选样”。

## 操作门禁

1. 先获得 A 授权的**私密真实图片与候选池**，不推测尚未交付的路径或 Hash。
2. B 审核 provenance、组划分、去重、许可；收到预算确认后才将实验协议状态变为 `frozen`。
3. 从已冻结的 V0 最佳 detector 权重在 B Cloud Studio GPU 提取候选 pool 特征并保存 SHA，运行两臂选样；验证 `8 + 8`、`group overlap=0`、hash/seed/权重版本一致。
4. A 对被选图片进行真实标注与独立审核；等预算与人力到位才运行各臂同规格模型训练，记录训练成本/标注耗时；不使用 locked_test 数据进行参数搜索。
5. 以固定评测集、同一评价单元和至少一次真实独立跑分比较两个 V1 候选及 V0 基线；输出效果、成本、局限性。若效果不佳，照实报告而不调换候选、删坏样本或伪造反馈。

**当前状态：** B 的选样互斥安全修复已经提交；A 的正式 19 组文件和预算仍待确认，所以不应提供假定现成的 Cloud Studio 输入命令，也不应现在启动 V1 正式训练。
