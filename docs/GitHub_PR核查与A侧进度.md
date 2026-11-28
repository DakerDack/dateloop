# DateLoop GitHub PR 核查（2026-11-06）

仓库：DakerDack/dateloop。检查范围：仓库 PR #1、#3、#4；审查基于 GitHub 上返回的指定提交与关键文件，未完成全量代码审计，也未本地运行 PR 的测试。搜索未发现其他 PR。

## PR #1 — 初始化脚手架

已合并（0d145097），新增目录占位文件及忽略规则。`.gitignore` 忽略 `data/raw/` 和 `data/versions/`，但没有覆盖目前本地 `data/label_studio/images/`、`Products-Real.zip`、复核清单等路径；这些本地大文件及可能含商品信息的材料不要直接加入仓库。迁入仓库前需单独确定忽略路径及可提交的审计内容。

## PR #3 — 契约草案

草稿，head `1f0c510af9ce15974f97e98a4a159ac017054380`。A 侧有两个需在冻结前解决的兼容点：

1. `contracts/schemas/common.schema.json` 的 ManifestRow 要求每行必须有 `annotation_id` 和 `annotation_sha256`，但 Split 包含 candidate_pool；未标注候选池无法按该规则表达。建议明确候选池独立清单，或按 split 条件允许候选池标注字段为空并增加测试，不能编造标注。
2. `group_id` 可缺失或为 null，无法单靠 schema 保证项目要求的分组隔离。建议在发布校验中对正式训练/验证/测试和可选候选池强制非空，并验证跨划分唯一归属。

当前本地 A 使用的 `dateloop-v0` 为易读版本名，契约使用 `ds_` + ULID；正式交付时需明确别名映射和不可变 ID。`smp_` ULID、规范 JSON 哈希与对象 URI 也需在发布转换环节生成并核验。转录保留原样；A 的 Label Studio 配置目前仅用于检测框预标注，OCR 真值仍需逐框复核，尚不是双方已冻结的最终配置。

## PR #4 — 服务、反馈及部署

非草稿，head `6992d332b6f6fe5c20065ef204402fec96820be0`。作者报告已完成 Postgres、迁移、独立 worker 和 Gradio 原型；真实模型仍是 Mock，“正确”反馈未持久化，B 已在 PR 中提出，现阶段不能当作闭环验收完成。

新增需检查的问题：`apps/api/app/postgres_store.py` 的 `claim_due_feedback` 一次把多个条目标记 syncing 并提交；`apps/api/app/worker.py` 随后获取客户端、逐项处理，发生异常时立即抛出。客户端初始化失败、进程中断，或第一条任务失败，均可能让已领取但未处理的其他条目永久停在 syncing：领取查询只选 pending/failed，没有可见的超时回收。应改为单条领取或引入可过期租约及崩溃回收，并测试批处理中失败及 worker 被终止后的恢复；外部创建 LS 任务成功但本地提交失败的重试还需服务端幂等或对账，避免重复任务。

## A 侧真实进度（对应 Issue #5）

本地 Products-Real ZIP SHA256 为 `31dff6e0045ab6f4683c9e20b5dd04fedd751c174b681193744a013637e38da6`，ZIP CRC 全通过；1,767 张可解码，检测到 1,977 个 date/exp 来源框。3 张需按 EXIF 旋转，1 个 due 框越界；字节完全重复为 0，不能据此认定没有同商品近重复。原 train 中 img_00348 与 img_00349 为可疑关联样例。来源标注尚未人工确认，分组、划分、OCR 真值、冻结 manifest 与候选池尚未完成；没有可交付的 locked_test 哈希或可靠交付日期。Label Studio 复核任务在本地备好，但未验证实际导入。未上传数据、未发送评论或提交审批。

接下来优先完成原始标注复核和商品分组，按组划分并独立验收，适配正式 ID 和 manifest，再交 B 验证数据加载。#3 的未标注清单兼容性及 #4 worker 回收问题需由相应负责人修正并验证。

## 2026-11-08 PR 状态补充

已尝试通过当前 GitHub Code Review 连接读取已附加的 PR #3/#4 检查状态，连接返回 “selected GitHub connection changed or is unavailable; Reopen Code Review”，因此本轮没有取得新的 PR head、评论或 CI 证据，也没有进行合并/审批。当前可确认的是本地 A 侧已完成 Label Studio 项目导入与自动 annotation 提交；PR 要求涉及的真实模型、分组隔离、正式 manifest 和 B 训练加载仍未被本地证据证明完成。

## 2026-11-08 GitHub CLI PR 检查

清空失效代理环境变量后，`gh` 成功读取仓库状态。当前 PR：

- PR #1：已合并。
- PR #3：OPEN/DRAFT，已被 PR #6 取代，不应单独审查。
- PR #4：OPEN，已被 PR #6 取代，不应单独审查。
- PR #6：OPEN，head `75b25e692f299d4df6f1cbb2c0784e4cb5ac30db`，CI 两个 `test` check 均 SUCCESS；reviewDecision 仍为空。PR #6 的最新 B 复审要求 A 提供真实可访问的 YOLO/OCR 资源、sample_id 追溯、非空 train/val/locked_test 和锁定测试核验。A 已在本地候选包新增 `handoff_manifest_local.json` 并通过路径检查，但仍未完成人工真值、同商品分组和正式冻结。

PR #6 明确未完成：真实模型权重/adapter、B 的真实 val 指标和 active 准入、A 的正式 manifest 对象级校验。A 当前能直接交付的是本地自动候选和完整资源追溯，不能冒称正式 V0。
2026-11-08：已将上述 A 侧现状同步到 GitHub Issue #5：https://github.com/DakerDack/dateloop/issues/5#issuecomment-6720141544。PR #6 当前两个 CI test 均通过，A 的本地候选包和限制已明确回复。

## 2026-11-08 后续核验与推进

- GitHub CLI 复查确认 PR #3/#4 仍为 OPEN，但作者已明确由 PR #6 取代；PR #6 仍 OPEN、非草稿，两个 `test` check 均 SUCCESS，尚无批准决定。
- Label Studio 全量导出已确认 1,767 条 active annotation 均 `completed_by=1`、`was_cancelled=false`，因此已提交为完成状态；其中 1,703 条是 source prediction 自动导入，`ground_truth=false`，仍不等于人工真值。
- 新增 `scripts/validate_local_handoff.py` 与 `data/review/dateloop_v0_auto_candidate/local_handoff_validation.json`：1,767 行清单、870/232/665 非空划分、1,977 YOLO 框、1,977 OCR 条目、5,511 路径检查和 3,534 哈希检查全部通过，0 issues；报告明确 `provisional_only=true`。
- 已生成 `locked_test_list_provisional.json/.csv`（665 行，SHA-256 `6874db5524b36fa3b8bb30f76f09dc45645d6b79ad05586f6c89ad8e85f93566`），仅为可复现快照，尚未正式冻结。
- 上述新证据已同步到 PR #6：https://github.com/DakerDack/dateloop/pull/6#issuecomment-6720353216。A 侧仍未声称完成人工框/OCR 复核、group_id 冻结、S3 对象上传或真实 candidate_pool。
- 2026-11-08 后续复查未发现新 PR 或新 CI 结果；PR #6 仍 OPEN、两个 `test` check 均 SUCCESS、reviewDecision 为空。Issue #5 的哈希更正已同步：https://github.com/DakerDack/dateloop/issues/5#issuecomment-6720435829。PR #6 哈希更正已同步：https://github.com/DakerDack/dateloop/pull/6#issuecomment-6720404497。
- A 侧新增 `scripts/check_training_preflight.py`：本地 YOLO `data.yaml`、train/val/locked_test 图片与标签、OCR 三份列表、跨划分不重叠和 OCR-to-sample 划分追溯均通过，`training_preflight.json` 为 `status=pass`、0 issues；这仍是格式/路径前置检查，不是 B 的真实训练或人工真值验收。
- PR #6 正式 manifest 与当前本地候选包的字段差距已写入 `data/review/dateloop_v0_auto_candidate/pr6_manifest_gap_report.json`，明确记录 `ds_/smp_/ann_` ID、`s3://` URI、reviewed group_id、时间字段和 hash 前缀缺口；不使用占位值伪造正式交付。
- 已直接修复 PR #6 的 `validate_manifest.py`：拒绝空 annotated manifest、强制 train/val/locked_test 三个划分非空，并对非法 row 返回校验错误；补齐示例 manifest 三个划分，新增单元测试。提交 `82bc9b2`、`2bdc0e3`、`b6edd19` 后两条 CI 均 SUCCESS（runs `42474204395`、`42474199742`）。
- 继续补齐 B 要求：PR #6 新增可选 `--locked-test-list`，支持 JSON/CSV 对账 locked_test 的 sample_id、image_sha256、annotation_sha256；提交 `4cc095a`、`266cd39` 后两条 CI 均 SUCCESS（runs `42475397864`、`42475394021`）。
- A 侧已用 `scripts/reconcile_locked_test.py` 将临时 locked-test 快照与本地 handoff 逐项对账：665/665 sample_id、group_id、图片哈希和标注哈希匹配，sidecar 哈希匹配；报告仍标记 `provisional_only=true`，不能替代人工分组冻结。
- 对账结果也已同步到 Issue #5：https://github.com/DakerDack/dateloop/issues/5#issuecomment-6720916079。
- 新增人工复核状态报告 `data/review/manual_review_status_20261108.json`：OCR 75/1,977 已确认，检测框 0/1,977，图片分组 0/1,767；已同步到 PR #6 和 Issue #5，明确 completed annotation 不等于人工真值。
- 已将剩余人工复核拆成每批最多 100 条的队列，索引 `data/review/manual_review_batches/index.json`，并同步到 Issue #5：https://github.com/DakerDack/dateloop/issues/5#issuecomment-6721035935。
- PR #6 最新校验补丁已请求 DakerDack 重新复审，并在评论中列出 `266cd39` 的校验范围：https://github.com/DakerDack/dateloop/pull/6#issuecomment-6721070687。
- B 复审提出的 locked-test 缺失/空哈希缺口已修复：PR #6 新增 `--locked-test-strict`，要求 group_id 和两个 `sha256:<64-hex>` 严格匹配，并补充 group/哈希负例；提交 `a969424`、`2232c74` 后两条 CI SUCCESS（runs `42483106484`、`42483101346`）。
- 已将 strict 门禁接入 `.github/workflows/ci.yml`，新增 `contracts/examples/locked_test_list.json` fixture；CI 实际执行 strict 命令并保留日志。提交 `9eff25a`、`6a5cf77` 后两条 CI SUCCESS（runs `42483757279`、`42483752278`）。
- DakerDack 已于 2026-11-08 复审确认示例 strict gate 已接入 CI；同时明确生产发布仍必须用真实 dataset_id/locked_test、真实对象可访问性和 A 的分组审计，示例 CI 不作为 V0/V1 开工依据。

## 2026-11-16 本地续检

当前 GitHub 连接未启用，不能把旧的 PR #6、#16 状态当作远端最新状态，也没有进行新的评论、审批或合并。远端动作恢复前，本地以 `data/review/A_requirements_audit_20261116.json`、`data/review/a_downstream_blocker_audit_20261116.json` 和 `data/review/label_studio_truth_audit_20261116.json` 为准。Label Studio SQLite 显示主项目 1,767 个 completion 全部带 `source-unreviewed` prediction，零条不带 prediction 的人工 annotation；本地 23 项数据测试通过。新的 100 张检测复核队列和修复后的本地启动脚本已准备好，仍不能替代人工确认或远端 PR 审查。

## 2026-11-17 远端连接续检

GitHub 连接仍未启用，PR 和 Issue 的最新状态无法读取，也没有执行远端评论、审批或推送。本地最新要求审计为 `data/review/A_requirements_audit_20261117.json`，下游阻塞和 Label Studio 真值审计继续显示人工检测、分组和 OCR 验收未完成。A 组 schedule 已改为每 10 分钟巡检。

已准备待 GitHub 连接恢复后发布的交接文本 `data/review/github_handoff_update_20261117.md`，内容包括当前验收计数、下游影响、复核入口和 B/C 需要提供的共享位置及配置字段。

## 2026-11-19 远端交接更新

- GitHub CLI 已恢复授权，`RyeYen` 可读取私有仓库并推送分支。
- 64 张 loader smoke ZIP 已上传到私有 pre-release `data-batch64-smoke-20261118`，资产大小 `19225523` bytes，SHA-256 为 `5738c8e0e2e472365bc6755f4a918ae04223c08aad437be024367b44e2fb8cbd`。
- 已在 Issue #5 和 PR #18 回报资产链接。PR #18 的两个 CI 检查通过，但 B 尚未回报真实 ZIP 下载、哈希和 loader preflight 结果。
- PR #16 已追加提交 `a2a33ff`，两个 CI 检查通过。正式 V0 仍等待人工检测框、OCR、group_id 和 split 冻结。
- 使用 PR #18 的 `check_handoff.py` 对同一 64 张真实 ZIP 完成本地只读预检，报告 `data/review/loader_smoke_preflight_20261119.json` 为 `status=passed`，train 52 张/63 框/63 OCR，val 12 张/12 框/12 OCR，ZIP SHA-256 匹配。该报告只证明联调 smoke，B 仍需在自己的环境独立下载并复算。
