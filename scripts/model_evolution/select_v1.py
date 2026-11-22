"""DateLoop V1：冻结候选池上的主动选样与同预算随机对照。"""

import argparse
import hashlib
import json
import math
import random
import re
from pathlib import Path

WEIGHTS = {
    "uncertainty": 0.5,
    "feedback": 0.2,
    "diversity": 0.3,
}

SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def normalized_embedding(values):
    if not isinstance(values, list) or not values:
        raise ValueError("embedding必须是非空数组")

    if any(
        type(v) not in (int, float) or not math.isfinite(v)
        for v in values
    ):
        raise ValueError("embedding包含非法数值")

    magnitude = math.sqrt(sum(v * v for v in values))

    if magnitude <= 1e-12:
        raise ValueError("embedding不能为零向量")

    return tuple(v / magnitude for v in values)


def unit_score(row, field):
    value = row.get(field)

    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or not 0 <= value <= 1
    ):
        raise ValueError(f"{field}必须在0到1之间")

    return float(value)


def load_candidates(path):
    rows = []
    seen = set()
    dimension = None

    with Path(path).open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue

            row = json.loads(line)

            if not isinstance(row, dict):
                raise ValueError(f"第{line_no}行不是对象")

            for field in ("sample_id", "group_id"):
                if not isinstance(row.get(field), str) or not row[field].strip():
                    raise ValueError(f"{field}不能为空")

            if row.get("split") != "pool":
                raise ValueError("候选池包含非pool样本")

            if any(
                field in row
                for field in ("gt_text", "ground_truth", "annotation", "label")
            ):
                raise ValueError("候选特征不能包含真值标签")

            if row["sample_id"] in seen:
                raise ValueError("重复sample_id")

            seen.add(row["sample_id"])

            embedding = normalized_embedding(row.get("embedding"))

            if dimension is None:
                dimension = len(embedding)

            if len(embedding) != dimension:
                raise ValueError("embedding维度不一致")

            rows.append({
                "sample_id": row["sample_id"],
                "group_id": row["group_id"],
                "uncertainty": unit_score(row, "uncertainty"),
                "feedback_score": unit_score(row, "feedback_score"),
                "_embedding": embedding,
            })

    if not rows:
        raise ValueError("候选池为空")

    return sorted(rows, key=lambda r: r["sample_id"])


def load_blocked_groups(path):
    groups = json.loads(Path(path).read_text(encoding="utf-8"))

    if not isinstance(groups, list):
        raise ValueError("排除组清单必须是JSON数组")

    if any(not isinstance(x, str) or not x.strip() for x in groups):
        raise ValueError("排除组包含非法group_id")

    if len(groups) != len(set(groups)):
        raise ValueError("排除组包含重复group_id")

    return set(groups)


def cosine_distance(a, b):
    return (1 - sum(x * y for x, y in zip(a, b))) / 2


def active_select(pool, budget):
    selected = []
    used_groups = set()

    for _ in range(budget):
        best = None
        best_key = None

        for row in pool:
            if row["group_id"] in used_groups:
                continue

            diversity = min(
                (
                    cosine_distance(row["_embedding"], s["_embedding"])
                    for s in selected
                ),
                default=1.0,
            )

            score = (
                WEIGHTS["uncertainty"] * row["uncertainty"]
                + WEIGHTS["feedback"] * row["feedback_score"]
                + WEIGHTS["diversity"] * diversity
            )

            key = (round(score, 12), row["sample_id"])

            if best_key is None or key > best_key:
                best = row
                best_key = key

        if best is None:
            raise ValueError("独立样本组数量不足")

        selected.append(best)
        used_groups.add(best["group_id"])

    return [
        {
            "sample_id": row["sample_id"],
            "group_id": row["group_id"],
        }
        for row in selected
    ]


def random_select(pool, budget, seed):
    groups = {}

    for row in pool:
        groups.setdefault(row["group_id"], []).append(row["sample_id"])

    rng = random.Random(seed)
    chosen_groups = rng.sample(sorted(groups), budget)

    return [
        {
            "group_id": group,
            "sample_id": rng.choice(sorted(groups[group])),
        }
        for group in chosen_groups
    ]


def select_pair(
    candidates, blocked_groups, source_metadata,
    manifest, model, budget, seed=42
):
    if type(budget) is not int or budget <= 0:
        raise ValueError("budget必须为正整数")

    if type(seed) is not int or seed < 0:
        raise ValueError("seed必须为非负整数")

    source = json.loads(
        Path(source_metadata).read_text(encoding="utf-8")
    )

    if (
        source.get("status") != "frozen"
        or source.get("smoke_only") is True
        or source.get("round_id") != "V1"
        or source.get("split") != "pool"
    ):
        raise ValueError("必须提供已冻结的非smoke V1候选来源")

    actual = {
        "candidates_sha256": sha256_file(candidates),
        "dataset_manifest_sha256": sha256_file(manifest),
        "source_model_sha256": sha256_file(model),
    }

    for field, value in actual.items():
        expected = source.get(field)

        if (
            not isinstance(expected, str)
            or not SHA256_PATTERN.fullmatch(expected)
            or expected != value
        ):
            raise ValueError(f"{field}来源哈希不匹配")

    rows = load_candidates(candidates)
    blocked = load_blocked_groups(blocked_groups)

    pool = [
        row for row in rows
        if row["group_id"] not in blocked
    ]

    distinct_groups = {row["group_id"] for row in pool}

    # Group-level disjointness is mandatory for a two-arm comparison:
    # selecting each arm independently from the same pool permits overlap.
    if len(distinct_groups) < 2 * budget:
        raise ValueError(
            f"可用独立组不足以组成互斥双臂："
            f"{len(distinct_groups)} < {2 * budget}"
        )

    active = active_select(pool, budget)
    active_groups = {row["group_id"] for row in active}
    remaining_pool = [
        row for row in pool if row["group_id"] not in active_groups
    ]
    # This is a conditional random comparator sampled from remaining
    # eligible groups, not a randomized causal trial.
    random_arm = random_select(remaining_pool, budget, seed)

    if active_groups.intersection(row["group_id"] for row in random_arm):
        raise ValueError("主动组与随机组存在重叠来源组")

    return {
        "schema_version": "0.1",
        "round_id": "V1",
        "status": "selection_only",
        "budget_unit": "images",
        "budget_per_arm": budget,
        "arm_disjoint_policy": "active_first_random_on_remaining_groups",
        "random_sampling_frame": "eligible groups excluding active-selected groups",
        "comparative_claim_limit": "offline selection pilot; not a causal estimate of feedback benefit",
        "seed": seed,
        "eligible_images": len(pool),
        "eligible_groups": len(distinct_groups),
        "candidates_sha256": actual["candidates_sha256"],
        "dataset_manifest_sha256": actual["dataset_manifest_sha256"],
        "source_model_sha256": actual["source_model_sha256"],
        "blocked_groups_sha256": sha256_file(blocked_groups),
        "source_metadata_sha256": sha256_file(source_metadata),
        "weights": WEIGHTS,
        "feedback_uncertainty_diversity": active,
        "random": random_arm,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", required=True)
    parser.add_argument("--blocked-groups", required=True)
    parser.add_argument("--source-metadata", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--budget", type=int, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    result = select_pair(
        args.candidates,
        args.blocked_groups,
        args.source_metadata,
        args.manifest,
        args.model,
        args.budget,
        args.seed,
    )

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    with output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print("V1 PAIRED SELECTION: PASS")
    print("Active:", len(result["feedback_uncertainty_diversity"]))
    print("Random:", len(result["random"]))
    print("Output:", output)


if __name__ == "__main__":
    main()
