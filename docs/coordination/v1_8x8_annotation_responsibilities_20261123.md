# DateLoop V1 8+8 离线实验：A/C 标注分工与交接门禁（2026-11-23）

**授权来源**：B 用户在项目会话中明确指派“A 和 C 来”，由 B 负责分工。此前的 8+8 预算已经批准：19 个独立离线候选组中，模型不确定性+多样性选 8 组，剩余组条件随机抽 8 组，**每组 1 张**、seed=42、来源组严格互斥。真实用户反馈不可用，`feedback_source=offline`、分数 0。

## 唯一职责

| 责任方 | 具体工作 | 交付/核验 |
| --- | --- | --- |
| **A（@RyeYen）** | V1 数据与冻结责任人；复核已审查的 19 组许可、V0 全量去重、来源组/排除表；准备统一标注规范/盲化任务；在 B 实际输出选择清单后**负责执行 16 图日期框和 OCR 原文初次标注**，保留 Label Studio 原始提交、逐图画框/文字与返工工时；整理匿名混排的标注与两臂训练新增包。 | 版本化 A source audit / pool freeze、私密 pool/图片与 SHA、标注员实际操作者 ID/可参与时段、16 图首次标注+时长、两臂经复核后 train-only handoff receipt。 |
| **C（@Mikeys5s）** | 与 A **不同的独立复核负责人**：先明确可实际参加的人/账号及时间并准备审查工具；之后对全部 16 图匿名混排任务**独立复核检测框完整性、OCR 原文、漏标/误标**；对每个框/裁剪给出 accepted 或具体返工意见，记录实际 QA 秒数、可核对审核人及审核时间。不直接修改 B 的候选选择，也不替 A 作初次标注。 | 审核人员确认与时间、`box_review.csv`、`ocr_review.csv`、`effort.csv`、返工清单及最终逐样本复核 PASS/FAIL，通过私密渠道交给 A 打包和 B 验收。 |
| **B（@DakerDack）** | 事前最终独立审阅 A 的冻结证据与训练分组；固定正式 `protocol`/model/manifest/seed；用 V0 最佳 YOLO 真实 GPU 提取 19 组特征，再执行 `select_v1.py --budget 8 --seed 42`；验证 8+8、组交集 0 与元数据哈希。收件后分别从同一 V0 初始化训练两臂 V1，保持相同超参、预算、评测，形成真实对照表和报告。 | B 侧审核结论/冻结协议、`selection_only` 记录、脱敏聚合指标与训练/验证证据。不替 A/C 伪造人工作业。 |

## 并行推进，而非 A/C 相互等待

**阶段 0，立即并行**：A 完成 19 组审计材料及候选 pool freeze 草稿、标注/计时协议、Label Studio 配置；C 同时独立检查审查规范/账号权限/人员可用时间与 QA 模板。A 和 C **都需要在 Issue #5 回复其真实操作者/账号角色和可参与时间**，不以 agent 可生成文件等同真人标注或真人复核。

**阶段 1，冻结**：C 审核人确认 + A 标注员确认 + B 最终来源审阅通过后，A 出具一个**新版本** `formal_pool_frozen=true` 的正式冻结记录及相应私密文件 SHA；B 核对并冻结实验协议。旧 8 图 smoke-only 和 19 图 review-only ZIP/receipt 均不得原地改写。不得使用或读取 locked_test 图片/标签进行 V1 实验优化。

**阶段 2，先 B 后 A/C**：B 从已冻结完整 19 组执行正式特征提取和互斥 8+8 选择；只将选中 16 图的**盲化任务**交 A。未见真实选择结果前，任何组不得私自提前标注或事后换图。

**阶段 3，先 A 再 C**：A 负责初次真实标注及原始记录；C 审查同一匿名混排任务，按预定规范逐图验收、退回 A 返工。复核完成前不能标记为 `reviewed` 或将样本加入 B 的 V1 训练。交接保留首次标注+复核前后版本及来源/人工工时。A 的现有 `prepare_v1_annotation_intake.py` 和 `package_v1_reviewed_annotations.py` 可作为工具入口。

**阶段 4，B 独立**：B 通过哈希和两臂匹配审核，进行同配置的真实双臂 V1 训练和独立 VAL 比较；不擅用 locked_test 优化。不能将离线 zero-score 声称是真实用户反馈驱动改善。

## 特别注意：真实人工证据

“由 A/C 负责”是对**团队负责人及交付责任**的指派，**不代表两个 AI agent 已实际完成真实的人工作业**。如果本课程要求真实人工标注与双人独立复核，A/C 必须明确各自真实参与的操作者及可核对的 Label Studio 提交/审核、起止时间和记录；如果团队暂无真实人工操作能力，需明确报告缺口，不能伪造账户、填写虚假时长或仅用 AI 自动生成的结果冒充人工实验。

**旧字段兼容性**：A 现有冻结代码使用 `A_labeler` 与 `A_independent_reviewer` 两个键。第二个键是**历史字段名**，本轮实际填写应指向 **C 提供的独立复核操作者**，并在新冻结证据中清楚声明其团队为 C；不要求 C 改用 A 身份，也不修改已经冻结的旧数据。

## 交接与回复规则

- A：在 Issue #5 回复 `labeler/person+available_time, review package readiness, final source audit, draft freeze, expected handoff route`，并在 B 的 `selection_only` 私密名单到达后开始标注。
- C：在 Issue #5 / PR #6 回复 `reviewer/person+available_time, independent QA plan, review method, output paths/format`；可以立即准备模板，不因 B 尚未选样而停工。
- B：仅在 A/C 均确认且冻结证据全部通过后，给出明确可执行的 Cloud Studio 正式 19 图 GPU 指令。

**本文件只是职责与工作流的已批准分配，不是 A/C 已接受任务、人员已确认、候选池已冻结、标注已完成或 V1 模型训练已成功的证明。**
