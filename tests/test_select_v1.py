import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.select_v1 import select_pair


@pytest.fixture
def sample(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    blocked = tmp_path / "blocked.json"
    manifest = tmp_path / "manifest.json"
    model = tmp_path / "model.bin"
    metadata = tmp_path / "source.json"

    rows = [
        {
            "sample_id": f"image_{i}",
            "group_id": f"group_{i}",
            "split": "pool",
            "uncertainty": (i + 1) / 10,
            "feedback_score": 0.5,
            "embedding": [1.0, float(i + 1)],
        }
        for i in range(6)
    ]

    candidates.write_text(
        "\n".join(json.dumps(x) for x in rows) + "\n",
        encoding="utf-8",
    )

    blocked.write_text(json.dumps(["group_0"]))
    manifest.write_text('{"version":"synthetic"}')
    model.write_bytes(b"synthetic-model")

    source = {
        "status": "frozen",
        "round_id": "V1",
        "split": "pool",
        "candidates_sha256": hashlib.sha256(
            candidates.read_bytes()
        ).hexdigest(),
        "dataset_manifest_sha256": hashlib.sha256(
            manifest.read_bytes()
        ).hexdigest(),
        "source_model_sha256": hashlib.sha256(
            model.read_bytes()
        ).hexdigest(),
    }

    metadata.write_text(json.dumps(source))

    return candidates, blocked, metadata, manifest, model


def test_equal_budget(sample):
    result = select_pair(*sample, budget=2)

    assert len(result["random"]) == 2
    assert len(result["feedback_uncertainty_diversity"]) == 2


def test_group_disjoint_across_arms(sample):
    # Five eligible groups, two per arm: one distinct group remains unused.
    result = select_pair(*sample, budget=2, seed=42)
    active = {row["group_id"] for row in result["feedback_uncertainty_diversity"]}
    random_arm = {row["group_id"] for row in result["random"]}
    assert len(active) == 2
    assert len(random_arm) == 2
    assert active.isdisjoint(random_arm)
    assert result["arm_disjoint_policy"] == "active_first_random_on_remaining_groups"


def test_rejects_insufficient_groups_for_two_arms(sample):
    # Five eligible groups are enough for one budget=3 arm but not two.
    with pytest.raises(ValueError, match="互斥双臂"):
        select_pair(*sample, budget=3)


def test_selected_groups_do_not_reappear_in_random(sample):
    for seed in range(10):
        result = select_pair(*sample, budget=2, seed=seed)
        active = {r["group_id"] for r in result["feedback_uncertainty_diversity"]}
        random_arm = {r["group_id"] for r in result["random"]}
        assert active.isdisjoint(random_arm)


def test_deterministic(sample):
    a = select_pair(*sample, budget=2, seed=42)
    b = select_pair(*sample, budget=2, seed=42)

    assert a == b


def test_blocked_groups_excluded(sample):
    result = select_pair(*sample, budget=2)

    for arm in ("random", "feedback_uncertainty_diversity"):
        groups = [x["group_id"] for x in result[arm]]

        assert "group_0" not in groups
        assert len(groups) == len(set(groups))


def test_budget_overflow(sample):
    with pytest.raises(ValueError, match="不足"):
        select_pair(*sample, budget=6)


def test_smoke_only_source_rejected_even_if_status_frozen(sample):
    candidates, blocked, metadata, manifest, model = sample
    source = json.loads(metadata.read_text(encoding="utf-8"))
    source["smoke_only"] = True
    metadata.write_text(json.dumps(source), encoding="utf-8")
    with pytest.raises(ValueError, match="smoke"):
        select_pair(*sample, budget=2)


def test_smoke_completed_source_rejected(sample):
    candidates, blocked, metadata, manifest, model = sample
    source = json.loads(metadata.read_text(encoding="utf-8"))
    source["status"] = "smoke_completed"
    metadata.write_text(json.dumps(source), encoding="utf-8")
    with pytest.raises(ValueError, match="冻结"):
        select_pair(*sample, budget=2)


def test_modified_pool_rejected(sample):
    candidates = sample[0]
    candidates.write_text(
        candidates.read_text() + "\n"
    )

    with pytest.raises(ValueError, match="哈希"):
        select_pair(*sample, budget=3)


def test_invalid_split_rejected(sample):
    candidates, blocked, metadata, manifest, model = sample

    rows = [
        json.loads(x)
        for x in candidates.read_text().splitlines()
    ]

    rows[1]["split"] = "test"

    candidates.write_text(
        "\n".join(json.dumps(x) for x in rows) + "\n"
    )

    source = json.loads(metadata.read_text())
    source["candidates_sha256"] = hashlib.sha256(
        candidates.read_bytes()
    ).hexdigest()
    metadata.write_text(json.dumps(source))

    with pytest.raises(ValueError, match="非pool"):
        select_pair(*sample, budget=3)


def test_duplicate_sample_rejected(sample):
    candidates, blocked, metadata, manifest, model = sample

    rows = [
        json.loads(x)
        for x in candidates.read_text().splitlines()
    ]

    rows[1]["sample_id"] = rows[0]["sample_id"]

    candidates.write_text(
        "\n".join(json.dumps(x) for x in rows) + "\n"
    )

    source = json.loads(metadata.read_text())
    source["candidates_sha256"] = hashlib.sha256(
        candidates.read_bytes()
    ).hexdigest()
    metadata.write_text(json.dumps(source))

    with pytest.raises(ValueError, match="重复"):
        select_pair(*sample, budget=3)
