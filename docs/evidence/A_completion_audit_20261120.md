# DateLoop A 组完成审计（2026-11-20）

## 已完成并有证据

- Products-Real 原始压缩包、SHA-256、ZIP 完整性、图片解码和来源结构审计。
- Label Studio 项目导入和 source prediction 血缘审计。
- 本地 YOLO/OCR 候选工作包、路径/哈希/训练前置格式检查。
- 首批 100 条检测框和 100 条 OCR 复核队列完整性校验：重复、缺失、已接受行和裁剪路径均为 0 errors。
- 64 图 B loader smoke 包：B 已独立复算 ZIP SHA-256、loader 预检和 HTTPS MinIO 只读 smoke GET/SHA。
- PR #16 已加入 smoke receipt、A 要求审计、复核队列校验和 OCR 词典预审证据；最后可信 head 为 `ffdaefd`，两条 CI SUCCESS。
- 本地脚本回归：25 tests，1 skipped，OK。

## 当前未完成

| 项目 | 当前证据 | 下游影响 |
|---|---|---|
| 检测框人工验收 | 0/1767 | B 正式 YOLO 训练和正式数据冻结等待 |
| OCR 人工核对 | 75/1977，剩余 1902 | B 正式 OCR 训练等待 |
| group_id 确认 | 0/1767，103 条 provisional | train/val/locked_test 不能正式冻结 |
| locked_test/manifest | 只有临时候选清单 | C strict 对象 GET/SHA 无法执行正式版本 |
| candidate_pool | 授权真实图片 0 条 | V1 候选池等待 B/C 提供来源 |
| Label Studio 真值 | 1767 条 completion 全带 `source-unreviewed` prediction，人工 annotation rows=0 | 自动预测不能作为人工真值 |
| GitHub 当日复核 | API 不可达，token invalid | 无法确认 2026-11-20 的远端新状态 |

## 人工复核入口

- 检测框：`data/review/manual_review_batches/boxes_001.csv`
- OCR：`data/review/manual_review_batches/ocr_001.csv`
- 分组：`data/review/manual_review_batches/groups_001.csv`
- 总入口：`data/review/index.html`

## 结论

`formal_v0_ready=false`。当前 A 组已完成可自动完成的审计、队列、文档和交接工作；剩余门槛必须由真实人工复核、group/split/locked_test 冻结、正式对象可读性验证完成。任何自动 prediction、来源转录、provisional 分组或 64 图 smoke 结果都不能替代正式人工真值。

## 远端恢复后的增量（2026-11-20）

- GitHub 已通过提升权限环境恢复访问。
- PR #6 当前 head `d1338d1`，PR #16 当前 head `a628949`，PR #18 当前 head `38ad51b`。
- PR #16 新提交的两条 CI 均 SUCCESS，已加入动态复核仪表盘和 2026-11-20 A 组证据。
- B 在 PR #18 回报 Cloud Studio 真实 V0 资产清单 `ASSET INVENTORY: PASS`，正式训练仍为 `PREFLIGHT: PENDING`。
- A 侧人工检测框、OCR、group_id 和 locked_test 状态没有变化。

