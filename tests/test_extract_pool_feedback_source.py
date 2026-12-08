"""Offline V1 feedback provenance regression tests; no GPU/private images."""
import pytest

from scripts.model_evolution.extract_pool_features import (
    feedback_source_for_metadata,
    read_feedback,
)


def test_implicit_smoke_zeros_not_misrepresented_as_real_feedback():
    scores = read_feedback(None, {"s1", "s2"}, smoke=True)
    assert scores == {"s1": 0.0, "s2": 0.0}
    assert feedback_source_for_metadata(None, None, scores) == "synthetic_zero"


def test_explicit_offline_zeros_have_offline_provenance():
    scores = {"s1": 0.0, "s2": 0}
    assert feedback_source_for_metadata("offline", "scores.json", scores) == "offline"


def test_explicit_offline_requires_file():
    with pytest.raises(ValueError, match="显式"):
        feedback_source_for_metadata("offline", None, {"s1": 0.0})


@pytest.mark.parametrize("scores", [
    {"s1": 0.5}, {"s1": 0.0, "s2": 0.01}, {"s1": -0.1},
])
def test_offline_rejects_nonzero_scores(scores):
    with pytest.raises(ValueError, match="非零"):
        feedback_source_for_metadata("offline", "scores.json", scores)


def test_legacy_external_marker_is_not_misrepresented_as_offline():
    assert feedback_source_for_metadata(None, "scores.json", {"s1": 0.0}) == "external"
    assert feedback_source_for_metadata("external", "scores.json", {"s1": 0.0}) == "external"


def test_no_real_scores_without_smoke():
    with pytest.raises(ValueError, match="冻结反馈评分"):
        read_feedback(None, {"s1"}, smoke=False)


def test_unsupported_feedback_source_rejected():
    with pytest.raises(ValueError, match="不支持"):
        feedback_source_for_metadata("real", "scores.json", {"s1": 0.0})
