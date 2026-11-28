import copy

import pytest

EXAMPLE_NAMES = [
    "sample",
    "annotation",
    "dataset_version",
    "manifest",
    "candidate_pool",
    "model_version",
    "admission_report",
    "admission_policy",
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
        if name in ("admission_report", "admission_policy"):
            assert schemas[name]["$ref"].endswith(
                "AdmissionReport" if name == "admission_report" else "AdmissionPolicy"
            )
            continue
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


@pytest.mark.parametrize(
    ("origin", "snapshot", "source_type", "expected_valid"),
    [
        ("preannotated", True, "absent", True),
        ("preannotated", False, "complete", True),
        ("preannotated", True, "complete", False),
        ("preannotated", False, "absent", False),
        ("preannotated", False, "missing_record", False),
        ("preannotated", False, "invalid_digest", False),
        ("manual", False, "complete", False),
    ],
)
def test_annotation_preannotation_provenance(validators, examples, origin, snapshot, source_type, expected_valid):
    from pydantic import ValidationError

    from apps.api.app.schemas import Annotation

    annotation = copy.deepcopy(examples["annotation"])
    annotation["origin"] = origin
    if snapshot:
        annotation["preannotation_snapshot_id"] = examples["prediction_snapshot"]["snapshot_id"]
    if source_type != "absent":
        source = {
            "archive_sha256": "sha256:" + "1" * 64,
            "annotation_path": "public-dataset/annotations.json",
            "annotation_sha256": "sha256:" + "2" * 64,
            "record_key": "example.jpg",
        }
        if source_type == "missing_record":
            del source["record_key"]
        if source_type == "invalid_digest":
            source["annotation_sha256"] = "invalid"
        annotation["preannotation_source"] = source

    assert (not errors(validators["annotation"], annotation)) == expected_valid
    if expected_valid:
        model = Annotation.model_validate(annotation)
        validators["annotation"].validate(model.model_dump(mode="json", exclude_none=True))
    else:
        with pytest.raises(ValidationError):
            Annotation.model_validate(annotation)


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
        "eval_dataset_id": bad["dataset_id"],
        "eval_split": "val",
        "sample_count": 10,
        "detection": {"mAP50": 0.80, "mAP50_95": 0.50},
        "ocr": {"exact_match": 0.80, "cer": 0.10},
        "e2e": None,
    }
    assert errors(validators["model_version"], bad)


def test_model_requires_exactly_two_components(validators, examples):
    bad = copy.deepcopy(examples["model_version"])
    bad["components"].append(copy.deepcopy(bad["components"][0]))
    assert errors(validators["model_version"], bad)


def test_component_requires_component_level_specs(validators, examples):
    bad = copy.deepcopy(examples["model_version"])
    del bad["components"][0]["input_shape"]
    assert errors(validators["model_version"], bad)


def test_component_separates_framework_and_artifact_format(validators, examples):
    bad = copy.deepcopy(examples["model_version"])
    bad["components"][0]["framework"] = "onnx"
    assert errors(validators["model_version"], bad)


def test_admission_report_example_is_valid(validators, examples):
    assert errors(validators["admission_report"], examples["admission_report"]) == []


def test_admission_rejects_zero_samples(validators, examples):
    bad = copy.deepcopy(examples["admission_report"])
    bad["metrics"]["sample_count"] = 0
    assert errors(validators["admission_report"], bad)


def test_admission_rejects_locked_test(validators, examples):
    bad = copy.deepcopy(examples["admission_report"])
    bad["metrics"]["eval_split"] = "locked_test"
    assert errors(validators["admission_report"], bad)


def test_admission_binds_model_and_weights(validators, examples):
    missing_model = copy.deepcopy(examples["admission_report"])
    del missing_model["model_id"]
    assert errors(validators["admission_report"], missing_model)

    missing_weight = copy.deepcopy(examples["admission_report"])
    missing_weight["component_weights"] = missing_weight["component_weights"][:1]
    assert errors(validators["admission_report"], missing_weight)


def test_registered_model_requires_passed_admission(validators, examples):
    model = copy.deepcopy(examples["model_version"])
    model["status"] = "registered"
    assert errors(validators["model_version"], model)

    pending = copy.deepcopy(examples["admission_report"])
    pending["decision"] = "pending"
    model["admission"] = pending
    assert errors(validators["model_version"], model)

    model["admission"]["decision"] = "passed"
    assert errors(validators["model_version"], model) == []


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
    assert len(model["components"]) == 2
    detector, recognizer = model["components"]
    assert detector["input_shape"] == [3, 640, 640]
    assert detector["artifact_format"] == "pt"
    assert detector["runtime"] == "ultralytics"
    assert recognizer["input_shape"] == [3, 48, 320]
    assert recognizer["artifact_format"] == "pdparams"
    assert recognizer["runtime"] == "paddleocr"
    for component in model["components"]:
        assert "preprocess" in component
        assert "postprocess" in component
    assert model["val_metrics"]["eval_split"] == "val"
    assert model["val_metrics"]["detection"]["mAP50"] is not None


def test_component_pad_value_requires_stage(validators, examples):
    bad = copy.deepcopy(examples["model_version"])
    del bad["components"][0]["preprocess"]["pad_stage"]
    assert errors(validators["model_version"], bad)


def test_detector_and_recognizer_pad_stages(validators, examples):
    detector, recognizer = examples["model_version"]["components"]
    assert detector["preprocess"]["pad_value"] == 114
    assert detector["preprocess"]["pad_stage"] == "pixel_domain"
    assert recognizer["preprocess"]["pad_value"] == 0
    assert recognizer["preprocess"]["pad_stage"] == "normalized_tensor"


def test_manifest_requires_group_and_resource_uris(validators, examples):
    missing_group = copy.deepcopy(examples["manifest"])
    missing_group["rows"][0]["group_id"] = None
    assert errors(validators["manifest"], missing_group)

    missing_image = copy.deepcopy(examples["manifest"])
    del missing_image["rows"][0]["image_uri"]
    assert errors(validators["manifest"], missing_image)

    missing_annotation_uri = copy.deepcopy(examples["manifest"])
    del missing_annotation_uri["rows"][0]["annotation_uri"]
    assert errors(validators["manifest"], missing_annotation_uri)


def test_manifest_rejects_candidate_pool_rows(validators, examples):
    bad = copy.deepcopy(examples["manifest"])
    bad["rows"][0]["split"] = "candidate_pool"
    assert errors(validators["manifest"], bad)


def test_candidate_pool_allows_unannotated_rows(validators, examples):
    assert errors(validators["candidate_pool"], examples["candidate_pool"]) == []

    annotated = copy.deepcopy(examples["candidate_pool"])
    annotated["rows"][0]["annotation_id"] = "ann_" + "01J8Z3K4Q5R6S7T8V9W0X1Y2Z3"
    assert errors(validators["candidate_pool"], annotated)


def test_correct_feedback_requires_empty_errors_and_confirmed_status(validators, examples):
    assert errors(validators["feedback"], examples["feedback_correct"]) == []

    with_errors = copy.deepcopy(examples["feedback_correct"])
    with_errors["error_types"] = ["glare"]
    assert errors(validators["feedback"], with_errors)

    wrong_status = copy.deepcopy(examples["feedback_correct"])
    wrong_status["status"] = "pending"
    assert errors(validators["feedback"], wrong_status)


def test_legacy_feedback_still_requires_error_type(validators, examples):
    legacy = copy.deepcopy(examples["feedback"])
    del legacy["is_correct"]
    assert errors(validators["feedback"], legacy) == []

    legacy["error_types"] = []
    assert errors(validators["feedback"], legacy)


def test_admission_policy_draft_is_valid_without_thresholds(validators, examples):
    draft = copy.deepcopy(examples["admission_policy"])
    draft["status"] = "draft"
    draft["min_sample_count"] = None
    for key in draft["thresholds"]:
        draft["thresholds"][key] = None
    assert errors(validators["admission_policy"], draft) == []


def test_admission_policy_active_requires_thresholds(validators, examples):
    active = copy.deepcopy(examples["admission_policy"])
    active["thresholds"]["min_detection_map50"] = None
    assert errors(validators["admission_policy"], active)
