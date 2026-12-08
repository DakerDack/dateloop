# DateLoop B：V1 离线对照实验协议（8+8 预算已批准；候选池尚未冻结）

> 状态：**budget_approved / pool_unfrozen / pre-registration**。B 用户明确批准每臂 8 个来源组、每组 1 张图片，共 16 张的离线探索性实验预算；这一授权**不等于** A/B 最终数据冻结、真实标注完成、实验结果通过、C 正式生产准入或部署授权。V0 正式 VAL 与八图真实 GPU smoke 已完成。

## 已核实的前置条件

- A 在 Issue #5 报告来自 Wikimedia Commons 的 **19 个独立来源组**。A 已通过授权私密渠道交付 8 组 smoke-only ZIP 和 19 组 review-only ZIP；B 已完成包级和成员 SHA 验证，8 图在 B Cloud Studio 真实 V0 YOLO GPU 特征抽取 PASS（256 维，无零检测），但**19 组候选仍然 `formal_pool_frozen=false`**。B 尚需最终审核 A 的许可归属、图片内容和与 V0 的排重材料。
- C 已确认没有真实生产反馈导出。离线候选的 **`feedback_source=offline`、`feedback_score=0`**；不得宣称已验证“用户反馈驱动的主动学习收益”。
- B V0 模型、`dataset_id`、manifest SHA、detector/OCR 训练元数据和 val-only 评测证据已冻结。**不接触 locked_test 训练或调参**。

## 已批准的标注预算（待 A 数据审核、人工执行能力确认）

- B 用户已批准：经过来源许可、去重、blocked-group 过滤后至少保留 **16 个独立 group**，主动选样组 **8 个 group、每组选 1 张图片**，条件随机对照组 **8 个 group、每组选 1 张图片**。两臂组互斥，合计 **16 张独立来源图片**；随机种子固定 **42**。每张图片内可能有多处日期区域，全部按同一标注规范记录，真实标注时长与日期区域数分别记录，以核查实际成本公平。
- 如果满足条件的独立组不足 16，**停止**正式 8+8；允许在明确标注 `smoke_only` 的小规模子集演练读取/特征，不把 smoke 当成正式对照。
- 模型比较须使用相同的 V0 初始化模型、训练参数、轮次数、标注规范和固定评测口径。真实训练与结果都尚未发生；不得预填增益数字。

## 必须先经 A 私密交接 / B 复核的材料

1. 候选池文件 `pool.jsonl`，每行必备 `sample_id`、`group_id`、`split=pool`、相对 `image_path`；实际图片在 B 私有工作区可读，不发布 GitHub。
2. 图片来源、作者、许可条款、许可归属链接、照片 SHA-256、原始分组依据与日期可见性审核；对正式 V0 所有 train/val/locked_test 的 exact/pHash 去重结果；无已知类别泄漏。
3. `blocked_groups.json`（合法 group_id 的 JSON 数组），包含已知禁用/训练/已使用来源组；候选池与 blocked-group 的 SHA 以及 A、B 双方审核日期。
4. 统一的标注规则、必要的独立审核与真实人工时间记录方式，标注前冻结分组与随机 seed。
5. 首批 8 组私密接收、验包与真实 GPU 特征 smoke 已 PASS，不重复执行。**预算已获 B 用户确认**；仅当 A/B 最终确认正式来源、许可、去重、标注人员与协议，并签署独立冻结记录后，才能冻结 ≥16 组的完整正式版本。

## B 端选样设计与代码限制

- 现有入口：`scripts/model_evolution/extract_pool_features.py`（真 YOLO V0 权重提特征，需实际 GPU 和图像），然后 `scripts/model_evolution/select_v1.py`。正式特征提取需要 `--protocol` 已冻结，并且提供 **逐 sample_id 的明确零反馈分** `--feedback`；不能用 `--smoke` 冒充正式。
- 修复前的 `select_pair()` 从同一完整 pool 分别选主动和随机组，可能跨臂重叠。B 在分支 `feat/b-loader-smoke-preflight` 改为**先按不确定性+多样性主动选取预算数，再从未被主动组占用的 eligible 来源组以 seed=42 进行随机对照**，并强制 `eligible_groups >= 2 * budget`。输出中会显式记录 `arm_disjoint_policy=active_first_random_on_remaining_groups`。
- 该分配方式保证**跨臂没有来源组重叠**和可复现，但随机组来自主动组之外的剩余候选，属于**条件随机对照**，并不是基于统一随机分配的无偏因果对照。可以作为课程离线探索性选样基线，不应据此宣称主动学习的因果增益或统计显著性。如果需严格因果比较，应事前扩充候选池并登记更强的实验设计。
- 评分实现权重 `uncertainty=0.5, feedback=0.2, diversity=0.3`。在离线试点 `feedback_score=0`，该 0.2 项无实际作用，因此应诚实地称为**不确定性/多样性 vs 条件随机**，不能把报告命名为“真实反馈主导选样”。

## 操作门禁

1. 先获得 A 授权的**私密真实图片与候选池**，不推测尚未交付的路径或 Hash。
2. B 审核 provenance、组划分、去重、许可；**预算已获确认**，但冻结仍必须等 A/B 的数据及来源最终审核、统一标注规范和人员/成本安排明确。不能只凭预算授权将 `protocol.status` 改为 `frozen`。
3. 从已冻结的 V0 最佳 detector 权重在 B Cloud Studio GPU 提取候选 pool 特征并保存 SHA，运行两臂选样；验证 `8 + 8`、`group overlap=0`、hash/seed/权重版本一致。
4. A 对被选图片进行真实标注与独立审核；等预算与人力到位才运行各臂同规格模型训练，记录训练成本/标注耗时；不使用 locked_test 数据进行参数搜索。
5. 以固定评测集、同一评价单元和至少一次真实独立跑分比较两个 V1 候选及 V0 基线；输出效果、成本、局限性。若效果不佳，照实报告而不调换候选、删坏样本或伪造反馈。

**当前状态：** 8 图真实 GPU smoke PASS；B 用户已批准 8+8 标注预算，B 已获得 A 的 19 组 review-only 私密包，但正式候选池仍未冻结。A 请完成最终来源与许可确认、独立组和 V0 排重核查、标注资源/时长方案；B 按 frozen source/manifest/model/seed 生成正式 19 组特征及互斥选样后，才将 16 张所选图片交给 A 进行真实人工标注。**尚未正式选样、标注或重训 V1，不得使用 `locked_test` 迭代调参。**

## 决策记录与冻结条件

- **预算决策**：B 用户在当前项目会话中明确接受此前提出的 8+8 方案；这是**标注名额/实验设计预算批准**，不授权发布私密样本到公开仓库，不代替 A 许可审核与实际标注人员确认。
- **固定比较对象**：V0 不确定性+多样性得分排序选出的 8 个独立 group，对比从主动组之外的剩余 eligible group 以 seed=42 抽出的 8 个条件随机 group；共从 19 组审核名单中最多取 16 组，未用的 3 组仅保留为候选，不进行替换式事后挑选。分组具体成员只能在冻结特征后由脚本实际算出，不能先填假名单。
- **观察终点**：统一标注/审核完成后，对两臂以相同 V0 权重、训练预算、配置运行真实实验，分别报告 detector mAP50/95、GT-crop OCR exact/CER、E2E raw exact recall、整图全对与真实标注时长；仅比较确实被训练和独立评估过的任务，避免以未测量项充数。比较是探索性条件对照，不宣称随机因果效果或反馈收益。
- **正式冻结门禁**：A 对 19 图来源/许可归属、V0 去重/排除组、候选 SHA 和人工标注配置完成最终签收；B 独立确认可用 19 个 group（至少16）及来源一致性，生成单独的 `status=frozen` 协议文件和 SHA。A 原 `review.json` 的 `formal_pool_frozen=false` 不得私下篡改，需留下新的可审计冻结记录。未完成前不运行正式选择器、不让 A 把选样当成真实标注清单。
- **离线信号**： `feedback_source=offline` 且逐样本分数为 0，不将 0.2 feedback 权重的无作用项误称真实用户反馈。
