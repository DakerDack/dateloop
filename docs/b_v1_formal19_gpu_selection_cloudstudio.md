# B V1 — Cloud Studio 正式 19 图 GPU 特征与 8+8 组互斥选样

> 条件：A 已私密提交新版 19 组 pool freeze，B 用户 Cloud Studio 实测 `B V1 FORMAL FREEZE ACCEPTANCE: PASS`。本步骤不训练模型、不标注、不使用 locked_test 读取或调参。本轮是 offline-zero-feedback 的不确定性/多样性选样 vs 剩余组条件随机对照；不能声称真实反馈收益或严格因果优势。

## 目录与既有输入

B 正式验收已生成私有 `/workspace/private_dateloop/v1_offline/formal19-r01/`：

- `B_final_freeze_acceptance.json`：用户实际终端验证 `status=B_FINAL_POOL_SOURCE_RECORD_ACCEPTED`
- `freeze_B_accepted.json`：不修改 A 原始冻结记录的 B 独立接受副本
- `protocol_frozen.yml`：B 已冻结的实验方案（JSON 文本兼容 YAML）
- `pool.jsonl`, `blocked_groups.json`, `feedback_scores.json`, `images/`：来自 A 原始 19 图 ZIP 的已验证字节

正式 V0 已训练的 YOLO 权重与 manifest 使用以前 V0 Gate 1/训练的相同路径。正式特征输出**另建新版本目录**，不得覆盖 8 图 smoke 数据或历史 19 图运行。

## 一次运行：fail-closed 检查 → GPU 19 图 → seed=42 选样 → 结果门禁

以下命令适用于 B Cloud Studio B 分支，上传的私有文件须已存在。若任何门禁失败，整个独立 bash 子进程中止，不继续选样。

```bash
bash <<'BASH'
set -euo pipefail
cd /workspace/dateloop-b-smoke
test "$(git branch --show-current)" = "feat/b-loader-smoke-preflight"
git fetch origin
git merge --ff-only origin/feat/b-loader-smoke-preflight

DATASET=ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8
EXP=v0-formal-20261122-r01
P=/workspace/private_dateloop/v1_offline/formal19-r01
OUT=/workspace/private_dateloop/evaluations/v1-offline-formal19-features-r01
MANIFEST="/workspace/private_dateloop/v0_gate1/$DATASET/manifest.json"
MODEL="/workspace/dateloop/outputs/model_evolution/$EXP/train/weights/best.pt"

# Strictly verify the previously accepted freeze, hashes and new output paths.
P="$P" OUT="$OUT" MANIFEST="$MANIFEST" MODEL="$MODEL" /workspace/.venvs/dateloop-smoke/bin/python - <<'PY'
import hashlib,json,os
from pathlib import Path
p, out = Path(os.environ['P']), Path(os.environ['OUT'])
m, model = Path(os.environ['MANIFEST']), Path(os.environ['MODEL'])
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
record=json.loads((p/'B_final_freeze_acceptance.json').read_text())
protocol=json.loads((p/'protocol_frozen.yml').read_text())
assert record['status']=='B_FINAL_POOL_SOURCE_RECORD_ACCEPTED'
assert record['eligible_images']==record['eligible_groups']==19
assert record['blocked_overlap']==0 and record['zero_offline_feedback']
assert sha(m)==record['dataset_manifest_sha256']==protocol['dataset_manifest_sha256']
assert sha(model)==record['source_model_sha256']==protocol['v0_detector_model_sha256']
for filename,key in [('pool.jsonl','pool_sha256'),('blocked_groups.json','blocked_groups_sha256'),('feedback_scores.json','feedback_sha256')]:
    assert sha(p/filename)==record[key],filename
assert protocol['status']=='frozen' and protocol['seed']==42
assert protocol['budget']=={'active_groups':8,'control_groups':8,'images_per_group':1}
assert not (out/'candidates.jsonl').exists()
assert not (out/'source_metadata.json').exists()
assert not (out/'selection_8x8_seed42.json').exists()
print('V1 FORMAL INPUT CHECK: PASS')
PY

/workspace/dateloop/.venv-yolo/bin/python scripts/model_evolution/extract_pool_features.py \
  --pool "$P/pool.jsonl" \
  --data-dir "$P" \
  --blocked-groups "$P/blocked_groups.json" \
  --manifest "$MANIFEST" \
  --model "$MODEL" \
  --feedback "$P/feedback_scores.json" \
  --feedback-source offline \
  --protocol "$P/protocol_frozen.yml" \
  --candidates-out "$OUT/candidates.jsonl" \
  --source-out "$OUT/source_metadata.json"

/workspace/.venvs/dateloop-smoke/bin/python scripts/model_evolution/select_v1.py \
  --candidates "$OUT/candidates.jsonl" \
  --blocked-groups "$P/blocked_groups.json" \
  --source-metadata "$OUT/source_metadata.json" \
  --manifest "$MANIFEST" \
  --model "$MODEL" \
  --budget 8 --seed 42 \
  --output "$OUT/selection_8x8_seed42.json"

OUT="$OUT" /workspace/.venvs/dateloop-smoke/bin/python - <<'PY'
import json,os
from pathlib import Path
out=Path(os.environ['OUT'])
source=json.loads((out/'source_metadata.json').read_text())
result=json.loads((out/'selection_8x8_seed42.json').read_text())
assert source['status']=='frozen' and source['smoke_only'] is False
assert source['feedback_source']=='offline' and source['candidate_count']==19
active=result['feedback_uncertainty_diversity']; control=result['random']
assert len(active)==len(control)==8 and result['seed']==42
assert not set(x['group_id'] for x in active) & set(x['group_id'] for x in control)
assert len({x['sample_id'] for x in active+control})==16
print('V1 8+8 PRIVATE SELECTION VERIFIED: PASS')
print('Eligible:',source['candidate_count'],'Active:',len(active),'Control:',len(control),'Group overlap: 0')
PY
BASH
```

期望关键日志：
- `V1 FORMAL INPUT CHECK: PASS`
- `ELIGIBLE SAMPLES: 19` 与 `YOLO POOL FEATURE EXTRACTION: PASS`
- `V1 PAIRED SELECTION: PASS`、`Active: 8`、`Random: 8`
- `V1 8+8 PRIVATE SELECTION VERIFIED: PASS`

正式结果含完整逐样本 ID、特征向量、图片 SHA、两臂成员映射；**不得把 `candidates.jsonl`、`source_metadata.json`、`selection_8x8_seed42.json` 公开提交 GitHub**。只通过授权私密渠道交给 A 准备匿名混排任务；A 完成真实标注后交 C 独立复核，再回交 B 训练。GitHub 仅披露汇总统计与状态。
