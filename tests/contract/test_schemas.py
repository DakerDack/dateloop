import copy

import pytest

EXAMPLE_NAMES = [
    "sample",
    "annotation",
    "dataset_version",
    "manifest",
    "model_version",
    "prediction_snapshot",
    "feedback",
    "reannotation_task",
    "deployment",
    "deployment_event",
]


def errors(validator, instance):
    return list(validator.iter_errors(instance))


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_examples_are_valid(validators, examples, name):
    assert name in examples, "missing example: " + name
    assert errors(validators[name], examples[name]) == []


def test_common_error_type_enum_is_frozen_size(schemas):
    error_types = schemas["common"]["$defs"]["ErrorType"]["enum"]
    assert len(error_types) == 13
    assert "wrong_character" in error_types
    assert "glare" in error_types


def test_all_object_schemas_reject_extra_fields(schemas):
    for name in EXAMPLE_NAMES:
        assert schemas[name]["additionalProperties"] is False


def test_sample_rejects_unknown_split(validators, examples):
    bad = copy.deepcopy(examples["sample"])
    bad["split"] = "holdout"
    assert errors(validators["sample"], bad)


def test_sample_requires_schema_version(validators, examples):
    bad = copy.deepcopy(examples["sample"])
    del bad["schema_version"]
    assert errors(validators["sample"], bad)


def test_annotation_rejects_negative_box(validators, examples):
    bad = copy.deepcopy(examples["annotation"])
    bad["boxes"][0]["x1"] = -1
    assert errors(validators["annotation"], bad)


def test_annotation_preannotated_requires_snapshot(validators, examples):
    bad = copy.deepcopy(examples["annotation"])
    bad["origin"] = "preannotated"
    bad["preannotation_snapshot_id"] = None
    assert errors(validators["annotation"], bad)


def test_dataset_rejects_negative_counts(validators, examples):
    bad = copy.deepcopy(examples["dataset_version"])
    bad["counts"]["train"] = -1
    assert errors(validators["dataset_version"], bad)


def test_model_requires_both_component_roles(validators, examples):
    bad = copy.deepcopy(examples["model_version"])
    bad["components"] = [
        c for c in bad["components"] if c["role"] == "detector"
    ]
    assert errors(validators["model_version"], bad)


def test_model_test_metrics_must_be_locked_test(validators, examples):
    bad = copy.deepcopy(examples["model_version"])
    bad["test_metrics"] = {
        "mAP50": 0.80,
        "sample_count": 10,
        "eval_dataset_id": bad["dataset_id"],
        "eval_split": "val",
    }
    assert errors(validators["model_version"], bad)


def test_prediction_rejects_unknown_parse_status(validators, examples):
    bad = copy.deepcopy(examples["prediction_snapshot"])
    bad["parsed_output"]["parse_status"] = "ok"
    assert errors(validators["prediction_snapshot"], bad)


def test_feedback_requires_at_least_one_error_type(validators, examples):
    bad = copy.deepcopy(examples["feedback"])
    bad["error_types"] = []
    assert errors(validators["feedback"], bad)


def test_feedback_rejects_bad_dedup_key(validators, examples):
    bad = copy.deepcopy(examples["feedback"])
    bad["dedup_key"] = "not-a-sha256"
    assert errors(validators["feedback"], bad)


def test_reannotation_rejects_unknown_sync_status(validators, examples):
    bad = copy.deepcopy(examples["reannotation_task"])
    bad["sync_status"] = "done"
    assert errors(validators["reannotation_task"], bad)


def test_reannotation_synced_requires_task_id(validators, examples):
    bad = copy.deepcopy(examples["reannotation_task"])
    bad["sync_status"] = "synced"
    bad["ls_task_id"] = None
    assert errors(validators["reannotation_task"], bad)


def test_reannotation_pending_can_have_no_task_id(validators, examples):
    pending = copy.deepcopy(examples["reannotation_task"])
    pending["sync_status"] = "pending"
    pending["ls_task_id"] = None
    pending["synced_at"] = None
    assert errors(validators["reannotation_task"], pending) == []


def test_deployment_rejects_traffic_ratio_above_100(validators, examples):
    bad = copy.deepcopy(examples["deployment"])
    bad["traffic_ratio"] = 101
    assert errors(validators["deployment"], bad)


def test_deployment_event_rejects_unknown_type(validators, examples):
    bad = copy.deepcopy(examples["deployment_event"])
    bad["event_type"] = "promote"
    assert errors(validators["deployment_event"], bad)


def test_dataset_counts_sum_invariant(examples):
    counts = examples["dataset_version"]["counts"]
    assert counts["train"] + counts["val"] + counts["locked_test"] + counts["candidate_pool"] == counts["total"]


def test_source_composition_sum_invariant(examples):
    version = examples["dataset_version"]
    composition = version["source_composition"]
    assert sum(composition.values()) == version["counts"]["total"]


def test_annotation_boxes_within_sample(examples):
    sample = examples["sample"]
    for box in examples["annotation"]["boxes"]:
        assert 0 <= box["x1"] < box["x2"] <= sample["width"]
        assert 0 <= box["y1"] < box["y2"] <= sample["height"]


def test_annotation_ocr_box_indices(examples):
    annotation = examples["annotation"]
    for item in annotation["ocr"]:
        assert 0 <= item["box_index"] < len(annotation["boxes"])


def test_manifest_group_ids_do_not_cross_splits(examples):
    groups = {}
    for row in examples["manifest"]["rows"]:
        group_id = row.get("group_id")
        if group_id:
            groups.setdefault(group_id, set()).add(row["split"])
    for splits in groups.values():
        assert len(splits) == 1


def test_feedback_snapshot_and_deployment_references(examples):
    feedback = examples["feedback"]
    snapshot = examples["prediction_snapshot"]
    deployment = examples["deployment"]
    assert feedback["snapshot_id"] == snapshot["snapshot_id"]
    assert feedback["deployment_id"] == snapshot["deployment_id"]
    assert feedback["model_id"] == snapshot["model_id"]
    assert deployment["deployment_id"] == snapshot["deployment_id"]


def test_reannotation_external_id_is_feedback_id(examples):
    assert examples["reannotation_task"]["external_id"] == examples["feedback"]["feedback_id"]
    assert examples["reannotation_task"]["feedback_id"] == examples["feedback"]["feedback_id"]


def test_model_components_roles_and_metrics(examples):
    model = examples["model_version"]
    roles = {component["role"] for component in model["components"]}
    assert roles == {"detector", "recognizer"}
    assert model["val_metrics"]["eval_split"] == "val"
