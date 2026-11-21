# DateLoop V0 并行交付与低阻塞协作方案（提案）

> 状态：**待 A/B/C 确认的协作提案**，不是已批准的流程变更。
> 2026-11-21 基于现有 PR #16（A 数据发布）、PR #18（B 模型）、PR #6（C 系统）、Issue #5 和现有 contracts；只调整任务边界和交接时机，不替换技术路线、不改旧历史数据、不降低数据真值/锁定测试门槛。

## 1. 症结与目标

现行链路经常被误用为所有任务的串行前置：
A 人工审核/冻结 → A/C S3 上传/GET/SHA → B 训练 → C native 接入。
最终交付确实依赖上述成果，但各方的日常开发不必等到上一方全部结束。

最近实际暴露：
- 5,523 对象、约 695.6 MB 的 A 正式包已本地冻结；上传通过 HTTPS 时报 unsigned headers，旧回执 0/5523。A 已有 put_object 重试与 GET/SHA 脚本。
- 旧正式包的 `dateloop-v0-formal-20261121` 与 C 的 `^ds_[0-9A-HJKMNP-TV-Z]{26}$` 不符。C 已明确新正式 ID `ds_C4E550DD3ED74A0299B303D98E`、旧名称仅用作 alias；A 仍须生成**新的、可追溯的**发布清单和哈希。
- B 已完成 Cloud Studio GPU、模型初始化权重、40项实际单元测试、OCR 原始裁剪联调及 V0 资产哈希；**尚未**正式训练。
- C 已在 PR #6 确认 CPU 默认/显式 CUDA、B 只产出原始 OCR/C 解析、manifest+pre/post/pipeline 校验；提交了新版 fail-closed adapter 骨架和测试，但**尚无真实推理**。

目标：每个责任方有可自行开展的任务；跨组沟通只发生于 **契约变化、不可替代的输入、验收失败**，而非日常进度逐项申请。

## 2. 职责不换人，但明确「产出者 / 验收者」

| 工作与唯一实施负责人 | 自主管理、无需对方逐次许可 | 验收者及其范围 |
| --- | --- | --- |
| **A 数据权威** | Label Studio/人工真值、group-aware split、locked_test 成员、manifest、ID 映射、发布包构建、上传、同版本重试回执、V1 授权候选池 | B 核实 train/val 下载和实际 loader 可用；C 只核实 schema/存储对象与哈希；不替 A 更改真值 |
| **B 算法权威** | YOLOv8n、PP-OCRv5_mobile_rec 训练/验证、预测框→OCR 原文及 confidence、框索引、端到端评价、原生 pipeline、artifact_manifest/environment.lock | C 核实原生产物与接口/版本/哈希，负责系统接入；A 不必逐轮审批 B 训练脚本 |
| **C 平台权威** | MinIO/TLS/S3 签名环境、API、NativeAdapter 骨架和运行、日期归一化/多日期、ModelVersion、准入/部署/回滚 | A/B 只验证自己的跨环境可读性与数据含义；不直接改 C 服务器或部署配置 |
| **B 协作看板维护** | 在 Issue #5 汇总 release gates 和证据链接，不充当审批代理、不过问 A/C 每项日常实现 | A/C 对自己产物和状态负责 |

关键原则：**实施负责人不因为外组暂时没有回复就停掉自己可独立完成的工作。**

## 3. 两类门禁，分离「可以研究/开发」与「可以正式发布」

### Gate 0 — Contract / local preparation（无需等外组真实产物）
- C 固定 schema、dataset_id 生成规则/本轮不可变 ID、native API 空壳/日期解析规范；用合成 fixture 和 Mock 验证接口，严禁伪装真实模型。
- A 直接在本地执行 frozen manifest/locked_test/label/group 验证，发布逐对象 `path,bytes,SHA256` inventory；在确认新 ID 后自助生成相应版本，保留旧包。
- B 可以验证权重、配置、loader、pre/post 合成 fixture、模型包格式与 CI；**不能**把联调数据或 mock 评分当正式 V0。
- 可提前互相提供**小而固定的 schema fixture**和 CI；无须等待全量图像或真实模型。

### Gate 1 — B 训练输入可用（建议修改，须 A/B/C 明确同意才执行）
满足 **A 人工审核和 group/split/locked_test 冻结**、不可变 dataset_id、正式 Manifest 与逐文件哈希、B 从批准的私密链路取得**相同冻结版本**并独立核对校验后，B 可以被授权使用已冻结的 train/val 开始正式 V0 训练。

**建议**：把「C 的 S3 全量对象 GET/SHA」从 B 开训的不可分拆条件，调整为 **正式共享存储发布/模型部署 Gate 2 的条件**；这样 C 的 HTTPS 上传故障不必阻塞 B GPU 训练。可采用 A 已使用过的**授权私有 Release/加密传输通道**作为独立训练输入来源，但必须核验相同 dataset_id、manifest SHA、inventory SHA、train/val 字节哈希、group 隔离和 locked_test 承诺；不能公开真实数据、不能把真实图像提交 Git、不能使用 locked_test 调参。

**注意：这项 Gate 1 拆分目前尚未获三方批准。批准之前，严格保持原有政策：B 正式 V0 训练继续等待 C 的真实对象 GET/SHA；B 只进行独立的工程准备。** 不能因“新文档建议”私自改 `status:draft` 或绕过 `--check`。

### Gate 2 — 数据发布与模型部署验收（不能省略）
- A 的正式 S3 前缀有完整上传回执，C/必要时 B 对真实对象执行 strict、实际 GET 和 SHA256；不能用 fixture CI 或小型 smoke 代替。
- B 交付真实训练出的两种权重、原生前后处理、环境锁、版本哈希、**基于真实冻结 val 的** mAP/OCR exact/CER 和 detector-predicted-box→OCR 端到端指标。
- C 做真正的 native load/预测验收、CPU 性能、ModelVersion/准入/切换/回滚与 fail-closed 验证；正式上线必须满足准入，不因 B 权重出现就自动批准。

## 4. 预先约定接口，减少“问一次等一次”

| 界面 | 唯一契约源 | 输入/交付要求 | 非阻塞自测 |
| --- | --- | --- | --- |
| 数据集 ID/URI | C 的 `contracts/schemas/common.schema.json` + `docs/data-sharing.md` | C 本轮一次性提供 `ds_C4E550DD3ED74A0299B303D98E`，A 使用并记录 alias，不再每次请示 | schema ID + prefix 一致性的自动检查；冲突 CI 直接失败 |
| A→B 数据 | A 的冻结 Manifest、locked_test 记录、`upload_inventory.json` | `dataset_id`、版本/sha、对象或已授权私有快照、train/val YOLO/OCR 索引 | B 只读 loader/sha/group/split 自测，不读 locked_test 内容做调参 |
| B→C 模型 | B 的 `docs/b_native_v0_handoff_draft.md` 与 C 的 `docs/native_adapter_interface.md` | `models/<model_id>/...`、两个真实组件、raw OCR/confidence/box_index、pre/post/pipeline hashes、`environment.lock` | C 用缺文件/坏hash/错版本合成 fixture 测 fail-closed；无真实权重前照样推进 |
| C 日期解析 | C 的 `normalized_date` / `dates[]` 兼容契约 | B **不做**日期语义或生产/到期分类；C 解析原文和多日期 | C 可用手工构造 OCR 原文例子做解析测试，不依赖真实 YOLO |
| 存储接口 | C HTTPS MinIO 服务与固定 S3 prefix | A 对已生成清单自助上传、逐对象回执；C 负责服务端签名/网关 | A 先单对象 smoke，失败即保留错误码证据；C 用自己的权限和相同签名路径独立复现 |

变更以上契约需对应代码和 CI 一起改，并给兼容性说明；文档口头同意不替代 schema 检查。未经双方同意不能静默变更 `dataset_id`、冻结哈希或 `ModelVersion`。

## 5. 各方有「可独立继续」的工作队列

**A（当前优先）**
- 以已确认的 `ds_C4E550DD3ED74A0299B303D98E` 构建新的**有版本记录**的 manifest/inventory/locked_test URI/哈希；原人工标注与组冻结不重做。
- 运行本地 strict 和对象字节校验，保留交接回执。通过已明确的 MinIO `put_object` 单对象 smoke 后再批量上传；若仍是签名问题，把最小复现/时间戳/请求方式交 C 调查，同时 A 继续本地发布校验和后续 V1 候选池准备（仅当有合法授权素材）。
- 数据内容不入 Git；只上报非敏感摘要、commit、sha、数量、失败码。

**B（当前优先）**
- 使用已冻结的模型初始化权重和实验草稿，建立 YOLO 输出框→crop→OCR 的**真实代码接口及合成端到端 fixture**；正式训练仍遵守 Gate 1 现行规则。
- 依据 C 已确认的 native 接口生成 pipeline 合同/测试样例、artifact_manifest 模板、raw OCR↔box_index 的语义说明；不造模型权重、注册号、正式精度。
- 有训练可用的、同版本冻结快照并经三方批准 Gate 1 后，先训练/验证 YOLO 与 OCR，再做预测框端到端评价；locked_test 只在最终明确授权时使用。

**C（当前优先）**
- 对 PR #6 新增的 fail-closed native 骨架继续做 CPU adapter 和日期解析器/多日期兼容单测，不依赖 B 训练权重。
- 对 A 的上传失败，从服务端检查 Proxy/S3 签名头；提供一个可重复的单对象 POST/PUT 验收路径，不每次改存储协议。
- 上传结束后自动执行 strict + 真实 GET/SHA 报告；后续再接 B 模型及真实部署。

## 6. 轻量协作机制：少开会、少来回、不可无期限搁置

1. **一个看板**：Issue #5 作为 V0 Release Gate 总入口，A 的实现细节仍在 PR #16、B 在 PR #18、C 在 PR #6；看板只放状态/链接，不复制巨量日志、不频繁催促。
2. **一个任务一个直接负责人 + 一位验收者**：谁做、什么证据算完成写明。只有证据确实不足、接口冲突或正式门禁改变时才跨组提出问题。
3. **双向交接模板**：`deliverable | immutable version/id | URI/path | SHA256 | status | validation evidence | consumer next action`；不能仅说“已经做好了”。
4. **阻塞报告模板**：`owner | blocking dependency | exact error | minimal reproduce | decision needed from whom | safe parallel work`；消息里一定带**可执行选项**（含默认建议），减少“一问一答”。
5. **响应约定建议**：会影响 Gate 的决策尽可能 24h 内答复；没有响应则继续本组不依赖该决策的任务，不自动推定对方同意，也不越权上线。超出 24h 的真阻塞在统一看板标记 `BLOCKED` 并指出唯一下一行动人。
6. **同步节奏**：每天最多一次摘要式状态（仅变化时更新）；跨组同步优先异步 Issue/PR，不把每个 CI/小提交都当请求确认。
7. **测试前移**：将 `ds_` ID 与 S3 prefix 一致性、A manifest/freeze/schema、B manifest/native 版本校验尽可能写成合成契约测试，在真实数据产生前就 CI fail，不再到发布当天才发现格式冲突。

## 7. 立即可执行顺序

1. **A**：使用 C 已确定的正式 `ds_` ID，重建可追溯发布版本、本地 strict → MinIO 单对象 smoke → 全量上传 → 本方回执；无需等 B。
2. **C**：独立维护 MinIO 签名路径的可用性，同时完成 native fail-closed/解析单测；实际对象出现即做 GET/SHA；无需等 B 权重。
3. **B**：独立完成推理 pipeline fixture/交付 schema；无需等 C 完成部署；若希望 S3 验收未完成时先训练，必须先取得三方对 Gate 1 拆分的明确同意。
4. **A/C/B**：在 Issue #5 对这份方案仅确认**责任边界、Gate 1 是否允许双通道、唯一验收标准**；以后常规执行照契约自助进行，无需反复审批。

**风险底线不变：不泄露密钥、不把图片放进 Git、不覆盖冻结资产、不变更既有锁定测试、不用临时/Mock 指标替代正式结果。**
