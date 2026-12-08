# DateLoop B — A→B V1 离线候选包接收与 Cloud Studio 试跑

> 2026-11-22。两个 ZIP 已上传到本次 ChatGPT 对话，由 B 侧独立检查 ZIP/receipt、全部成员 SHA、元数据引用、组互斥与零反馈分。**这不是文件已经进入 Cloud Studio 的证明。** 来源许可与 V0 图像去重仍以 A 的交接记录为依据，B 尚未比对私有 V0 原图集合。

## 交接状态

| 包 | 用途 | 来源组 | SHA（前 12 位） | B 独立检查 | 正式冻结 |
|---|---|---:|---|---|---|
| `v1_offline_pipeline_pilot_8_handoff.zip` | 8 组特征抽取 smoke | 8 | `a0febe4ded0e` | PASS | NO |
| `v1_offline_shortlist_19_review_only.zip` | 19 组来源与候选审查 | 19 | `a0703fc695db` | PASS | NO |

- 8 组 ZIP 中 SHA256SUMS 列出的 14 个成员均已核对；19 组为 25 个成员。
- 19 组包含 8 组的完全相同图片字节、样本 ID、来源组 ID、相对图片路径。
- 排除名单包含 1711 个组；两份包各自与该排除名单交集为 0。此项只确认包内元数据，没有再次核实 A 的 V0 排除组名单是否完整。
- 逐样本 `feedback_scores.json` 全部为 0，属于 offline-only；没有真实生产反馈。所有图片来源、许可、原始 URL、作者已带在 attribution 文件中，后续提交和展示需保留许可归属信息。
- `review.json` 的 `formal_pool_frozen=false`、`formal_budget_approved=false`，未获批准前不能作正式两臂训练。
- A 回执的 `B_received=false` 表示 A 打包时尚未获 B 收件回执；ChatGPT 对话内已接收并检查，但**还未被证实保存在 B Cloud Studio**。不要覆盖修改 A 原回执，用 B 独立结果记录后续验收。

## 在 Cloud Studio 中运行（只需要上传这 4 个现成文件）

先用 Cloud Studio 文件上传功能把两个 `.zip` 和两个 `*_receipt.json` 原样放入 **`/workspace/private_dateloop/v1_offline/handoff/`**。它们不应放入 Git 仓库、公开 Release 或 Docker build context。之后在 **B Cloud Studio 终端**执行：

```bash
cd /workspace/dateloop-b-smoke

git status --short
# 如果出现本地未提交修改，请先处理，不要强制重置。
git fetch origin
git merge --ff-only origin/feat/b-loader-smoke-preflight

HANDOFF=/workspace/private_dateloop/v1_offline/handoff
PILOT=/workspace/private_dateloop/v1_offline/pilot8
PY=/workspace/.venvs/dateloop-smoke/bin/python

"$PY" scripts/model_evolution/verify_v1_offline_handoff.py \
  --archive "$HANDOFF/v1_offline_pipeline_pilot_8_handoff.zip" \
  --receipt "$HANDOFF/v1_offline_pipeline_pilot_8_handoff_receipt.json" \
  --extract-dir "$PILOT"

"$PY" scripts/model_evolution/verify_v1_offline_handoff.py \
  --archive "$HANDOFF/v1_offline_shortlist_19_review_only.zip" \
  --receipt "$HANDOFF/v1_offline_shortlist_19_review_only_receipt.json"
```

以上两个命令应各自打印 `B V1 HANDOFF PREFLIGHT: PASS`。解压函数禁止覆盖现有 `PILOT` 目录，若先前已提取应先检查文件内容，勿删除旧证据。

## 仅进行 8 组真实 V0 YOLO GPU 特征提取 smoke

以下命令复用 V0 已训练的最佳 YOLOv8n 权重和同一正式冻结 dataset 的 manifest，**只看 8 张新候选图片，不读取 locked_test 对象**。`--smoke` 标记新来源**不是正式冻结**，也不会执行 V1 模型训练。

```bash
DATASET=ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8
EXPERIMENT=v0-formal-20261122-r01
MANIFEST="/workspace/private_dateloop/v0_gate1/$DATASET/manifest.json"
MODEL="/workspace/dateloop/outputs/model_evolution/$EXPERIMENT/train/weights/best.pt"
OUT="/workspace/private_dateloop/evaluations/v1-offline-pilot8-features-r01"

# 确认两个输入来自 B 之前已通过的 V0 Gate 1 / 训练产物。
test -f "$MANIFEST" && test -f "$MODEL" || { echo 'V0 input missing'; exit 1; }

/workspace/dateloop/.venv-yolo/bin/python \
  scripts/model_evolution/extract_pool_features.py \
  --smoke \
  --pool "$PILOT/pool.jsonl" \
  --data-dir "$PILOT" \
  --blocked-groups "$PILOT/blocked_groups.json" \
  --manifest "$MANIFEST" \
  --model "$MODEL" \
  --candidates-out "$OUT/candidates.jsonl" \
  --source-out "$OUT/source_metadata.json"
```

预期 `YOLO POOL FEATURE EXTRACTION: PASS`，且 `ELIGIBLE SAMPLES: 8`。本轮未传 `--feedback` 是因为 8 组所有离线反馈都已验证为 0，smoke 入口会明确以零反馈作为选样信号；绝不把它解释为真实用户反馈。

**注意：** smoke metadata 的 `status=smoke_completed`、`smoke_only=true`，正式双臂选样已设门禁拒绝这类来源。19 组候选尚未冻结、预算未核准，不能用它直接运行正式 `select_v1.py` 或 V1 重训。

## 接下来由谁完成

A：提交 19 组清单的最终来源与许可复核、被冻结的 pool 版本、blocked group 核对、实际人工标注人力和等额预算。B：确认正式实验设计（8 组主动 + 8 组条件随机为建议草案），在 A/B 冻结后使用 V0 最佳权重生成正式 19 组特征与互斥两臂名单；之后再做人工标注和对照训练。本阶段没有 V1 效果数字，也没有生产回流效果证据。