#!/usr/bin/env python3
"""Generate DateLoop JSON Schemas, examples, and OpenAPI draft.

Run from the repository root:

    python scripts/generate_contracts.py

The generated files are intentionally committed so A/B can review the
machine-readable contract alongside docs/contracts/data_contract_v1.md.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "contracts" / "schemas"
EXAMPLE_DIR = ROOT / "contracts" / "examples"
OPENAPI_PATH = ROOT / "contracts" / "openapi.json"

SCHEMA_URI = "https://dateloop.local/schemas/"

# Valid Crockford Base32 ULID suffixes (26 chars, no I/L/O/U).
U1 = "01J8Z3K4Q5R6S7T8V9W0X1Y2Z3"
U2 = "01J8Z3K4Q5R6S7T8V9W0X1Y2Z4"
U3 = "01J8Z3K4Q5R6S7T8V9W0X1Y2Z2"
U4 = "01J8Z3K4Q5R6S7T8V9W0X1Y2Z5"

SMP = "smp_" + U1
ANN = "ann_" + U1
DS = "ds_" + U1
DS_PARENT = "ds_" + U3
MDL = "mdl_" + U1
ART1 = "art_" + U1
ART2 = "art_" + U2
DEP = "dep_" + U1
SNAP = "snap_" + U1
FB = "fb_" + U1
FB2 = "fb_" + U2
RTASK = "rtask_" + U1
EVT = "evt_" + U1

H1 = "sha256:" + ("a" * 64)
H2 = "sha256:" + ("b" * 64)
H3 = "sha256:" + ("c" * 64)
H4 = "sha256:" + ("d" * 64)
H5 = "sha256:" + ("e" * 64)
H6 = "sha256:" + ("f" * 64)
H7 = "sha256:" + ("1" * 64)

CREATED = "2026-11-04T10:00:00Z"
UPDATED = "2026-11-04T10:05:00Z"
COMMIT = "515f816260cc20226b5ccf8a8c308b35f771a86a"


def ref(name):
    return {"$ref": "#/$defs/" + name}


def sref(name):
    return {"$ref": "common.schema.json#/$defs/" + name}


def id_schema(prefix):
    return {"type": "string", "pattern": "^" + prefix + "_[0-9A-HJKMNP-TV-Z]{26}$"}


def obj(name, title, required, properties, description=None):
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_URI + name + ".schema.json",
        "title": title,
        "type": "object",
        "additionalProperties": False,
        "required": required,
        "properties": properties,
    }
    if description:
        schema["description"] = description
    return schema


def common_defs():
    return {
        "SchemaVersion": {"const": "v1"},
        "DateTime": {"type": "string", "format": "date-time"},
        "Sha256": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$"},
        "GitCommit": {"type": "string", "pattern": "^[0-9a-f]{7,64}$"},
        "S3Uri": {"type": "string", "pattern": "^s3://[A-Za-z0-9][A-Za-z0-9._-]*/.+$"},
        "GroupId": {"type": "string", "pattern": "^[A-Za-z0-9_.-]{1,64}$"},
        "PseudoId": {"type": "string", "pattern": "^anon_[A-Za-z0-9_-]{4,64}$"},
        "SampleId": id_schema("smp"),
        "AnnotationId": id_schema("ann"),
        "DatasetId": id_schema("ds"),
        "ModelId": id_schema("mdl"),
        "ArtifactId": id_schema("art"),
        "DeploymentId": id_schema("dep"),
        "SnapshotId": id_schema("snap"),
        "FeedbackId": id_schema("fb"),
        "TaskLinkId": id_schema("rtask"),
        "EventId": id_schema("evt"),
        "Source": {
            "type": "string",
            "enum": ["initial_self_capture", "public_dataset", "online_feedback", "synthetic"],
        },
        "Split": {"type": "string", "enum": ["train", "val", "locked_test", "candidate_pool"]},
        "AnnotatedSplit": {"type": "string", "enum": ["train", "val", "locked_test"]},
        "Mime": {"type": "string", "enum": ["image/jpeg", "image/png", "image/webp"]},
        "Origin": {"type": "string", "enum": ["manual", "preannotated"]},
        "ReviewStatus": {"type": "string", "enum": ["pending", "accepted", "corrected", "rejected"]},
        "BoxLabel": {"type": "string", "enum": ["date_region", "batch_code"]},
        "FeedbackStatus": {
            "type": "string",
            "enum": ["pending", "syncing", "converted", "confirmed", "failed", "rejected"],
        },
        "SyncStatus": {"type": "string", "enum": ["pending", "synced", "failed"]},
        "ModelStatus": {"type": "string", "enum": ["candidate", "registered", "retired"]},
        "DeploymentStatus": {
            "type": "string",
            "enum": ["candidate", "active", "rolled_back", "retired"],
        },
        "DeploymentEventType": {
            "type": "string",
            "enum": ["switch", "rollback", "health_fail", "admission_pass", "admission_fail"],
        },
        "ParseStatus": {"type": "string", "enum": ["success", "partial", "failed"]},
        "NullReason": {"type": "string", "enum": ["no_text", "unreadable", "out_of_scope", "other"]},
        "OptimizationKind": {"type": "string", "enum": ["none", "onnx", "int8", "pruned"]},
        "ComponentRole": {"type": "string", "enum": ["detector", "recognizer"]},
        "Framework": {"type": "string", "enum": ["ultralytics", "paddleocr", "other"]},
        "ArtifactFormat": {"type": "string", "enum": ["pt", "pdparams", "onnx", "other"]},
        "Runtime": {"type": "string", "enum": ["ultralytics", "paddleocr", "onnxruntime", "other"]},
        "ColorSpace": {"type": "string", "enum": ["RGB", "BGR"]},
        "ResizeMode": {"type": "string", "enum": ["letterbox", "RecResizeImg", "resize", "none"]},
        "PadStage": {"type": "string", "enum": ["pixel_domain", "normalized_tensor", "none"]},
        "ColorConversion": {"type": "string", "enum": ["none", "BGR_to_RGB", "RGB_to_BGR"]},
        "DecodeMode": {"type": "string", "enum": ["yolo", "ctc"]},
        "CoordinateMapping": {"type": "string", "enum": ["letterbox_to_original", "none"]},
        "Device": {"type": "string", "enum": ["cpu", "cuda"]},
        "ErrorType": {
            "type": "string",
            "enum": [
                "missed_date_region",
                "false_positive_region",
                "box_offset",
                "wrong_character",
                "missing_character",
                "extra_character",
                "format_parse_error",
                "blur",
                "glare",
                "tilt",
                "occlusion",
                "low_resolution",
                "other",
            ],
        },
        "Box": {
            "type": "object",
            "additionalProperties": False,
            "required": ["x1", "y1", "x2", "y2", "label"],
            "properties": {
                "x1": {"type": "number", "minimum": 0},
                "y1": {"type": "number", "minimum": 0},
                "x2": {"type": "number", "minimum": 0},
                "y2": {"type": "number", "minimum": 0},
                "label": ref("BoxLabel"),
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
        },
        "OcrItem": {
            "type": "object",
            "additionalProperties": False,
            "required": ["box_index", "raw_text", "normalize_rule_version"],
            "properties": {
                "box_index": {"type": "integer", "minimum": 0},
                "raw_text": {"type": "string"},
                "normalized_text": {"type": ["string", "null"]},
                "normalize_rule_version": {"type": "string", "minLength": 1},
                "null_reason": {"oneOf": [ref("NullReason"), {"type": "null"}]},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
        },
        "Counts": {
            "type": "object",
            "additionalProperties": False,
            "required": ["total", "train", "val", "locked_test", "candidate_pool"],
            "properties": {
                "total": {"type": "integer", "minimum": 0},
                "train": {"type": "integer", "minimum": 0},
                "val": {"type": "integer", "minimum": 0},
                "locked_test": {"type": "integer", "minimum": 0},
                "candidate_pool": {"type": "integer", "minimum": 0},
            },
        },
        "SourceComposition": {
            "type": "object",
            "additionalProperties": False,
            "required": ["initial_self_capture", "public_dataset", "online_feedback", "synthetic"],
            "properties": {
                "initial_self_capture": {"type": "integer", "minimum": 0},
                "public_dataset": {"type": "integer", "minimum": 0},
                "online_feedback": {"type": "integer", "minimum": 0},
                "synthetic": {"type": "integer", "minimum": 0},
            },
        },
        "DetectionMetrics": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "mAP50": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                "mAP50_95": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
            },
        },
        "OcrMetrics": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "exact_match": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                "cer": {"type": ["number", "null"], "minimum": 0},
            },
        },
        "E2EMetrics": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "accuracy": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                "definition_version": {"type": ["string", "null"]},
            },
        },
        "ValMetrics": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "eval_dataset_id",
                "eval_split",
                "sample_count",
                "detection",
                "ocr",
                "e2e",
            ],
            "properties": {
                "eval_dataset_id": ref("DatasetId"),
                "eval_split": {"const": "val"},
                "sample_count": {"type": "integer", "minimum": 0},
                "detection": {"oneOf": [ref("DetectionMetrics"), {"type": "null"}]},
                "ocr": {"oneOf": [ref("OcrMetrics"), {"type": "null"}]},
                "e2e": {"oneOf": [ref("E2EMetrics"), {"type": "null"}]},
            },
        },
        "TestMetrics": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "eval_dataset_id",
                "eval_split",
                "sample_count",
                "detection",
                "ocr",
                "e2e",
            ],
            "properties": {
                "eval_dataset_id": ref("DatasetId"),
                "eval_split": {"const": "locked_test"},
                "sample_count": {"type": "integer", "minimum": 0},
                "detection": {"oneOf": [ref("DetectionMetrics"), {"type": "null"}]},
                "ocr": {"oneOf": [ref("OcrMetrics"), {"type": "null"}]},
                "e2e": {"oneOf": [ref("E2EMetrics"), {"type": "null"}]},
            },
        },
        "AdmissionMetrics": {
            "type": "object",
            "additionalProperties": False,
            "required": ["eval_dataset_id", "eval_split", "sample_count", "detection", "ocr"],
            "properties": {
                "eval_dataset_id": ref("DatasetId"),
                "eval_split": {"const": "val"},
                "sample_count": {"type": "integer", "minimum": 1},
                "detection": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["mAP50"],
                    "properties": {
                        "mAP50": {"type": "number", "minimum": 0, "maximum": 1},
                        "mAP50_95": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                    },
                },
                "ocr": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["exact_match", "cer"],
                    "properties": {
                        "exact_match": {"type": "number", "minimum": 0, "maximum": 1},
                        "cer": {"type": "number", "minimum": 0},
                    },
                },
                "e2e": {"oneOf": [ref("E2EMetrics"), {"type": "null"}]},
            },
        },
        "AdmissionReport": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "policy_version",
                "report_uri",
                "decision",
                "evaluated_at",
                "model_id",
                "dataset_id",
                "component_weights",
                "metrics",
            ],
            "properties": {
                "policy_version": {"type": "string", "minLength": 1},
                "report_uri": ref("S3Uri"),
                "decision": {"type": "string", "enum": ["passed", "failed", "pending"]},
                "evaluated_at": ref("DateTime"),
                "model_id": ref("ModelId"),
                "dataset_id": ref("DatasetId"),
                "component_weights": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["artifact_id", "weights_sha256"],
                        "properties": {
                            "artifact_id": ref("ArtifactId"),
                            "weights_sha256": ref("Sha256"),
                        },
                    },
                },
                "metrics": ref("AdmissionMetrics"),
                "checks": {"type": "object"},
            },
        },
        "AdmissionPolicy": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "schema_version",
                "policy_version",
                "status",
                "min_sample_count",
                "thresholds",
                "created_at",
            ],
            "properties": {
                "schema_version": {"const": "v1"},
                "policy_version": {"type": "string", "minLength": 1},
                "status": {"type": "string", "enum": ["draft", "active", "retired"]},
                "min_sample_count": {"type": ["integer", "null"], "minimum": 1},
                "thresholds": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "min_detection_map50",
                        "min_ocr_exact_match",
                        "max_ocr_cer",
                        "max_p95_latency_ms",
                        "max_size_bytes",
                    ],
                    "properties": {
                        "min_detection_map50": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                        "min_ocr_exact_match": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                        "max_ocr_cer": {"type": ["number", "null"], "minimum": 0},
                        "max_p95_latency_ms": {"type": ["number", "null"], "minimum": 0},
                        "max_size_bytes": {"type": ["integer", "null"], "minimum": 0},
                    },
                },
                "description": {"type": ["string", "null"]},
                "created_at": ref("DateTime"),
                "notes": {"type": ["string", "null"]},
            },
            "if": {
                "required": ["status"],
                "properties": {"status": {"const": "active"}},
            },
            "then": {
                "required": ["min_sample_count"],
                "properties": {
                    "min_sample_count": {"type": "integer", "minimum": 1},
                    "thresholds": {
                        "type": "object",
                        "required": [
                            "min_detection_map50",
                            "min_ocr_exact_match",
                            "max_ocr_cer",
                        ],
                        "properties": {
                            "min_detection_map50": {"type": "number", "minimum": 0, "maximum": 1},
                            "min_ocr_exact_match": {"type": "number", "minimum": 0, "maximum": 1},
                            "max_ocr_cer": {"type": "number", "minimum": 0},
                        },
                    },
                },
            },
        },
        "Latency": {
            "type": "object",
            "additionalProperties": False,
            "required": ["p50_ms", "p95_ms", "device"],
            "properties": {
                "p50_ms": {"type": "number", "minimum": 0},
                "p95_ms": {"type": "number", "minimum": 0},
                "device": ref("Device"),
                "batch_size": {"type": "integer", "minimum": 1},
                "warmup": {"type": "integer", "minimum": 0},
                "runs": {"type": "integer", "minimum": 1},
            },
        },
        "Component": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "artifact_id",
                "role",
                "weights_uri",
                "weights_sha256",
                "framework",
                "artifact_format",
                "runtime",
                "version",
                "input_shape",
                "preprocess",
                "postprocess",
            ],
            "properties": {
                "artifact_id": ref("ArtifactId"),
                "role": ref("ComponentRole"),
                "weights_uri": ref("S3Uri"),
                "weights_sha256": ref("Sha256"),
                "framework": ref("Framework"),
                "artifact_format": ref("ArtifactFormat"),
                "runtime": ref("Runtime"),
                "version": {"type": "string", "minLength": 1},
                "input_shape": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 3,
                    "items": {"type": "integer", "minimum": 1},
                },
                "preprocess": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["version"],
                    "properties": {
                        "version": {"type": "string", "minLength": 1},
                        "color_space": {"oneOf": [ref("ColorSpace"), {"type": "null"}]},
                        "color_conversion": {
                            "oneOf": [ref("ColorConversion"), {"type": "null"}]
                        },
                        "resize_mode": {"oneOf": [ref("ResizeMode"), {"type": "null"}]},
                        "pad_value": {"type": ["number", "null"]},
                        "pad_stage": {"oneOf": [ref("PadStage"), {"type": "null"}]},
                        "normalize": {
                            "oneOf": [
                                {
                                    "type": "object",
                                    "additionalProperties": False,
                                    "properties": {
                                        "mean": {
                                            "type": "array",
                                            "items": {"type": "number"},
                                        },
                                        "std": {
                                            "type": "array",
                                            "items": {"type": "number"},
                                        },
                                        "scale": {"type": ["number", "null"]},
                                    },
                                },
                                {"type": "null"},
                            ]
                        },
                    },
                    "allOf": [
                        {
                            "if": {
                                "required": ["pad_value"],
                                "properties": {"pad_value": {"type": "number"}},
                            },
                            "then": {
                                "required": ["pad_stage"],
                                "properties": {
                                    "pad_stage": {
                                        "type": "string",
                                        "enum": ["pixel_domain", "normalized_tensor"],
                                    }
                                },
                            },
                        }
                    ],
                },
                "postprocess": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["version"],
                    "properties": {
                        "version": {"type": "string", "minLength": 1},
                        "decode": {"oneOf": [ref("DecodeMode"), {"type": "null"}]},
                        "coordinate_mapping": {
                            "oneOf": [ref("CoordinateMapping"), {"type": "null"}]
                        },
                    },
                },
            },
        },
        "Optimization": {
            "type": "object",
            "additionalProperties": False,
            "required": ["kind"],
            "properties": {
                "kind": ref("OptimizationKind"),
                "source_model_id": {"oneOf": [ref("ModelId"), {"type": "null"}]},
                "accuracy_delta": {"type": ["number", "null"]},
                "notes": {"type": ["string", "null"]},
            },
        },
        "Detection": {
            "type": "object",
            "additionalProperties": False,
            "required": ["box", "label", "score"],
            "properties": {
                "box": ref("Box"),
                "label": ref("BoxLabel"),
                "score": {"type": "number", "minimum": 0, "maximum": 1},
            },
        },
        "OcrResult": {
            "type": "object",
            "additionalProperties": False,
            "required": ["box_index", "text"],
            "properties": {
                "box_index": {"type": "integer", "minimum": 0},
                "text": {"type": "string"},
                "normalized_text": {"type": ["string", "null"]},
                "score": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
            },
        },
        "ParsedOutput": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "detections",
                "ocr",
                "normalized_date",
                "date_format",
                "parse_status",
                "warnings",
            ],
            "properties": {
                "detections": {"type": "array", "items": ref("Detection")},
                "ocr": {"type": "array", "items": ref("OcrResult")},
                "normalized_date": {"type": ["string", "null"]},
                "date_format": {"type": ["string", "null"]},
                "parse_status": ref("ParseStatus"),
                "warnings": {"type": "array", "items": {"type": "string"}},
            },
        },
        "ManifestRow": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "sample_id",
                "group_id",
                "split",
                "image_uri",
                "image_sha256",
                "annotation_id",
                "annotation_sha256",
                "annotation_uri",
            ],
            "properties": {
                "sample_id": ref("SampleId"),
                "group_id": ref("GroupId"),
                "split": ref("AnnotatedSplit"),
                "image_uri": ref("S3Uri"),
                "image_sha256": ref("Sha256"),
                "annotation_id": ref("AnnotationId"),
                "annotation_sha256": ref("Sha256"),
                "annotation_uri": ref("S3Uri"),
            },
            "description": (
                "One annotated train/val/locked_test row. group_id is mandatory and must "
                "not cross splits; candidate_pool rows use the separate candidate-pool manifest."
            ),
        },
        "CandidatePoolRow": {
            "type": "object",
            "additionalProperties": False,
            "required": ["sample_id", "group_id", "image_uri", "image_sha256", "source"],
            "properties": {
                "sample_id": ref("SampleId"),
                "group_id": ref("GroupId"),
                "image_uri": ref("S3Uri"),
                "image_sha256": ref("Sha256"),
                "source": ref("Source"),
                "source_ref": {"type": ["string", "null"]},
                "annotation_id": {"oneOf": [ref("AnnotationId"), {"type": "null"}]},
                "annotation_sha256": {"oneOf": [ref("Sha256"), {"type": "null"}]},
                "annotation_uri": {"oneOf": [ref("S3Uri"), {"type": "null"}]},
                "created_at": ref("DateTime"),
            },
            "allOf": [
                {
                    "if": {
                        "required": ["annotation_id"],
                        "properties": {"annotation_id": {"type": "string"}},
                    },
                    "then": {
                        "required": ["annotation_sha256", "annotation_uri"],
                        "properties": {
                            "annotation_sha256": {"type": "string"},
                            "annotation_uri": {"type": "string"},
                        },
                    },
                }
            ],
            "description": (
                "Unlabelled candidate-pool row. annotation fields are optional; when "
                "annotation_id is present, its hash and URI are required. Candidate-pool "
                "rows never enter training, tuning, admission, or locked_test."
            ),
        },
    }


def object_schemas():
    schemas = {}

    schemas["sample"] = obj(
        "sample",
        "DateLoop Sample",
        [
            "schema_version",
            "sample_id",
            "image_uri",
            "image_sha256",
            "width",
            "height",
            "mime",
            "source",
            "split",
            "created_at",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "sample_id": sref("SampleId"),
            "image_uri": sref("S3Uri"),
            "image_sha256": sref("Sha256"),
            "width": {"type": "integer", "minimum": 1},
            "height": {"type": "integer", "minimum": 1},
            "mime": sref("Mime"),
            "source": sref("Source"),
            "source_ref": {"type": ["string", "null"]},
            "group_id": {"oneOf": [sref("GroupId"), {"type": "null"}]},
            "split": sref("Split"),
            "privacy_flags": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
            "created_at": sref("DateTime"),
        },
        "One original image and its source/split metadata.",
    )

    schemas["annotation"] = obj(
        "annotation",
        "DateLoop Annotation",
        [
            "schema_version",
            "annotation_id",
            "sample_id",
            "boxes",
            "ocr",
            "annotator_id",
            "origin",
            "review_status",
            "label_config_version",
            "annotation_sha256",
            "created_at",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "annotation_id": sref("AnnotationId"),
            "sample_id": sref("SampleId"),
            "boxes": {"type": "array", "items": sref("Box")},
            "ocr": {"type": "array", "items": sref("OcrItem")},
            "annotator_id": {"type": "string", "minLength": 1},
            "origin": sref("Origin"),
            "preannotation_snapshot_id": {"oneOf": [sref("SnapshotId"), {"type": "null"}]},
            "preannotation_source": {
                "type": ["object", "null"],
                "additionalProperties": False,
                "required": ["archive_sha256", "annotation_path", "annotation_sha256", "record_key"],
                "properties": {
                    "archive_sha256": sref("Sha256"),
                    "annotation_path": {"type": "string", "minLength": 1},
                    "annotation_sha256": sref("Sha256"),
                    "record_key": {"type": "string", "minLength": 1},
                },
            },
            "review_status": sref("ReviewStatus"),
            "label_config_version": {"type": "string", "minLength": 1},
            "duration_sec": {"type": ["number", "null"], "minimum": 0},
            "annotation_sha256": sref("Sha256"),
            "created_at": sref("DateTime"),
        },
        "Human or pre-annotation result for one sample.",
    )
    schemas["annotation"]["if"] = {"properties": {"origin": {"const": "preannotated"}}}
    schemas["annotation"]["then"] = {
        "oneOf": [
            {
                "required": ["preannotation_snapshot_id"],
                "properties": {
                    "preannotation_snapshot_id": {"type": "string"},
                    "preannotation_source": {"type": "null"},
                },
            },
            {
                "required": ["preannotation_source"],
                "properties": {
                    "preannotation_snapshot_id": {"type": "null"},
                    "preannotation_source": {"type": "object"},
                },
            },
        ],
    }
    schemas["annotation"]["else"] = {"properties": {"preannotation_source": {"type": "null"}}}

    schemas["dataset_version"] = obj(
        "dataset_version",
        "DateLoop Dataset Version",
        [
            "schema_version",
            "dataset_id",
            "parent_dataset_id",
            "manifest_uri",
            "manifest_sha256",
            "counts",
            "source_composition",
            "split_policy_version",
            "label_config_version",
            "frozen",
            "created_by",
            "created_at",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "dataset_id": sref("DatasetId"),
            "dataset_alias": {"type": ["string", "null"], "maxLength": 128},
            "parent_dataset_id": {"oneOf": [sref("DatasetId"), {"type": "null"}]},
            "manifest_uri": sref("S3Uri"),
            "manifest_sha256": sref("Sha256"),
            "candidate_pool_manifest_uri": {"oneOf": [sref("S3Uri"), {"type": "null"}]},
            "candidate_pool_manifest_sha256": {"oneOf": [sref("Sha256"), {"type": "null"}]},
            "counts": sref("Counts"),
            "source_composition": sref("SourceComposition"),
            "split_policy_version": {"type": "string", "minLength": 1},
            "label_config_version": {"type": "string", "minLength": 1},
            "frozen": {"type": "boolean"},
            "created_by": {"type": "string", "minLength": 1},
            "created_at": sref("DateTime"),
            "notes": {"type": ["string", "null"]},
        },
        "An immutable dataset version and its manifest pointer.",
    )

    schemas["manifest"] = obj(
        "manifest",
        "DateLoop Dataset Manifest",
        [
            "schema_version",
            "dataset_id",
            "parent_dataset_id",
            "created_at",
            "split_policy_version",
            "label_config_version",
            "rows",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "dataset_id": sref("DatasetId"),
            "parent_dataset_id": {"oneOf": [sref("DatasetId"), {"type": "null"}]},
            "created_at": sref("DateTime"),
            "split_policy_version": {"type": "string", "minLength": 1},
            "label_config_version": {"type": "string", "minLength": 1},
            "rows": {"type": "array", "items": sref("ManifestRow")},
        },
        "Canonical dataset manifest; rows sorted by sample_id before hashing. "
        "Contains only annotated train/val/locked_test rows; candidate_pool has its own manifest.",
    )

    schemas["candidate_pool"] = obj(
        "candidate_pool",
        "DateLoop Candidate Pool Manifest",
        [
            "schema_version",
            "dataset_id",
            "created_at",
            "rows",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "dataset_id": sref("DatasetId"),
            "created_at": sref("DateTime"),
            "rows": {"type": "array", "items": sref("CandidatePoolRow")},
            "notes": {"type": ["string", "null"]},
        },
        "Separate candidate-pool manifest; rows never enter training or admission.",
    )

    schemas["model_version"] = obj(
        "model_version",
        "DateLoop Model Version",
        [
            "schema_version",
            "model_id",
            "dataset_id",
            "config_uri",
            "config_hash",
            "git_commit",
            "components",
            "val_metrics",
            "eval_script_commit",
            "environment_lock_uri",
            "status",
            "created_by",
            "created_at",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "model_id": sref("ModelId"),
            "dataset_id": sref("DatasetId"),
            "config_uri": sref("S3Uri"),
            "config_hash": sref("Sha256"),
            "git_commit": sref("GitCommit"),
            "components": {
                "type": "array",
                "minItems": 2,
                "maxItems": 2,
                "items": sref("Component"),
            },
            "pipeline_version": {"type": "string", "minLength": 1},
            "val_metrics": sref("ValMetrics"),
            "test_metrics": {"oneOf": [sref("TestMetrics"), {"type": "null"}]},
            "admission": {"oneOf": [sref("AdmissionReport"), {"type": "null"}]},
            "latency_ms": {"oneOf": [sref("Latency"), {"type": "null"}]},
            "size_bytes": {"type": ["integer", "null"], "minimum": 0},
            "optimization": {"oneOf": [sref("Optimization"), {"type": "null"}]},
            "eval_script_commit": sref("GitCommit"),
            "environment_lock_uri": sref("S3Uri"),
            "status": sref("ModelStatus"),
            "created_by": {"type": "string", "minLength": 1},
            "created_at": sref("DateTime"),
        },
        "A deployable model version: exactly one detector and one recognizer.",
    )
    schemas["model_version"]["properties"]["components"]["allOf"] = [
        {
            "contains": {
                "required": ["role"],
                "properties": {"role": {"const": "detector"}},
            },
            "minContains": 1,
            "maxContains": 1,
        },
        {
            "contains": {
                "required": ["role"],
                "properties": {"role": {"const": "recognizer"}},
            },
            "minContains": 1,
            "maxContains": 1,
        },
    ]
    schemas["model_version"]["if"] = {"properties": {"status": {"const": "registered"}}}
    schemas["model_version"]["then"] = {
        "required": ["admission"],
        "properties": {
            "admission": {
                "type": "object",
                "required": ["decision"],
                "properties": {"decision": {"const": "passed"}},
            }
        },
    }

    schemas["admission_report"] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_URI + "admission_report.schema.json",
        "title": "DateLoop Admission Report",
        "$ref": "common.schema.json#/$defs/AdmissionReport",
    }

    schemas["admission_policy"] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_URI + "admission_policy.schema.json",
        "title": "DateLoop Admission Policy",
        "$ref": "common.schema.json#/$defs/AdmissionPolicy",
    }

    schemas["prediction_snapshot"] = obj(
        "prediction_snapshot",
        "DateLoop Prediction Snapshot",
        [
            "schema_version",
            "snapshot_id",
            "request_id",
            "sample_id",
            "deployment_id",
            "model_id",
            "image_sha256",
            "image_uri",
            "raw_output_uri",
            "parsed_output",
            "latency_ms",
            "preprocess_version",
            "postprocess_version",
            "simulated",
            "created_at",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "snapshot_id": sref("SnapshotId"),
            "request_id": {"type": "string", "minLength": 1},
            "sample_id": {"oneOf": [sref("SampleId"), {"type": "null"}]},
            "deployment_id": sref("DeploymentId"),
            "model_id": sref("ModelId"),
            "image_sha256": sref("Sha256"),
            "image_uri": sref("S3Uri"),
            "raw_output_uri": sref("S3Uri"),
            "parsed_output": sref("ParsedOutput"),
            "latency_ms": {"type": "number", "minimum": 0},
            "preprocess_version": {"type": "string", "minLength": 1},
            "postprocess_version": {"type": "string", "minLength": 1},
            "simulated": {"type": "boolean"},
            "created_at": sref("DateTime"),
        },
        "Immutable prediction record referenced by feedback.",
    )

    schemas["feedback"] = obj(
        "feedback",
        "DateLoop Feedback",
        [
            "schema_version",
            "feedback_id",
            "snapshot_id",
            "sample_id",
            "image_sha256",
            "model_id",
            "deployment_id",
            "error_types",
            "reporter_pseudo_id",
            "report_count",
            "dedup_key",
            "priority",
            "status",
            "created_at",
            "updated_at",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "feedback_id": sref("FeedbackId"),
            "snapshot_id": sref("SnapshotId"),
            "sample_id": sref("SampleId"),
            "image_sha256": sref("Sha256"),
            "model_id": sref("ModelId"),
            "deployment_id": sref("DeploymentId"),
            "is_correct": {"type": ["boolean", "null"]},
            "error_types": {
                "type": "array",
                "uniqueItems": True,
                "items": sref("ErrorType"),
            },
            "corrected_text": {"type": ["string", "null"], "maxLength": 2000},
            "corrected_boxes": {
                "oneOf": [{"type": "array", "items": sref("Box")}, {"type": "null"}]
            },
            "comment": {"type": ["string", "null"], "maxLength": 2000},
            "reporter_pseudo_id": sref("PseudoId"),
            "report_count": {"type": "integer", "minimum": 1},
            "dedup_key": sref("Sha256"),
            "priority": {"type": "number", "minimum": 0},
            "status": sref("FeedbackStatus"),
            "ls_task_id": {"type": ["string", "null"]},
            "created_at": sref("DateTime"),
            "updated_at": sref("DateTime"),
        },
        "User feedback and dedup/priority metadata. is_correct=true means the user "
        "confirmed the prediction; it is persisted but never queued for reannotation. "
        "is_correct=false or absent keeps the legacy error-feedback rule (>=1 error_type).",
    )
    schemas["feedback"]["allOf"] = [
        {
            "if": {
                "required": ["is_correct"],
                "properties": {"is_correct": {"const": True}},
            },
            "then": {
                "properties": {
                    "error_types": {"maxItems": 0},
                    "status": {"enum": ["confirmed"]},
                }
            },
        },
        {
            "if": {
                "required": ["is_correct"],
                "properties": {"is_correct": {"const": False}},
            },
            "then": {"properties": {"error_types": {"minItems": 1}}},
        },
        {
            "if": {"not": {"required": ["is_correct"]}},
            "then": {"properties": {"error_types": {"minItems": 1}}},
        },
        {
            "if": {
                "required": ["is_correct"],
                "properties": {"is_correct": {"type": "null"}},
            },
            "then": {"properties": {"error_types": {"minItems": 1}}},
        },
    ]

    schemas["reannotation_task"] = obj(
        "reannotation_task",
        "DateLoop Reannotation Task",
        [
            "schema_version",
            "task_link_id",
            "feedback_id",
            "ls_project_id",
            "external_id",
            "sync_status",
            "attempts",
            "created_at",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "task_link_id": sref("TaskLinkId"),
            "feedback_id": sref("FeedbackId"),
            "ls_project_id": {"type": "string", "minLength": 1},
            "ls_task_id": {"oneOf": [{"type": "string", "minLength": 1}, {"type": "null"}]},
            "external_id": {"type": "string", "minLength": 1},
            "sync_status": sref("SyncStatus"),
            "attempts": {"type": "integer", "minimum": 0},
            "last_error": {"type": ["string", "null"]},
            "next_retry_at": {"type": ["string", "null"], "format": "date-time"},
            "created_at": sref("DateTime"),
            "synced_at": {"type": ["string", "null"], "format": "date-time"},
        },
        "Mapping between feedback and a Label Studio task.",
    )
    schemas["reannotation_task"]["if"] = {"properties": {"sync_status": {"const": "synced"}}}
    schemas["reannotation_task"]["then"] = {
        "required": ["ls_task_id", "synced_at"],
        "properties": {
            "ls_task_id": {"type": "string", "minLength": 1},
            "synced_at": {"type": "string", "format": "date-time"},
        },
    }

    schemas["deployment"] = obj(
        "deployment",
        "DateLoop Deployment",
        [
            "schema_version",
            "deployment_id",
            "model_id",
            "status",
            "previous_deployment_id",
            "traffic_ratio",
            "operator",
            "created_at",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "deployment_id": sref("DeploymentId"),
            "model_id": sref("ModelId"),
            "status": sref("DeploymentStatus"),
            "previous_deployment_id": {"oneOf": [sref("DeploymentId"), {"type": "null"}]},
            "admission_report_uri": {"oneOf": [sref("S3Uri"), {"type": "null"}]},
            "admission_policy_version": {"type": ["string", "null"]},
            "traffic_ratio": {"type": "number", "minimum": 0, "maximum": 100},
            "activated_at": {"type": ["string", "null"], "format": "date-time"},
            "operator": {"type": "string", "minLength": 1},
            "reason": {"type": ["string", "null"]},
            "created_at": sref("DateTime"),
        },
        "Active/candidate/rollback deployment record.",
    )

    schemas["deployment_event"] = obj(
        "deployment_event",
        "DateLoop Deployment Event",
        [
            "schema_version",
            "event_id",
            "deployment_id",
            "event_type",
            "operator",
            "result",
            "created_at",
        ],
        {
            "schema_version": sref("SchemaVersion"),
            "event_id": sref("EventId"),
            "deployment_id": sref("DeploymentId"),
            "event_type": sref("DeploymentEventType"),
            "from_model_id": {"oneOf": [sref("ModelId"), {"type": "null"}]},
            "to_model_id": {"oneOf": [sref("ModelId"), {"type": "null"}]},
            "operator": {"type": "string", "minLength": 1},
            "reason": {"type": ["string", "null"]},
            "result": {"type": "string", "enum": ["success", "failed"]},
            "created_at": sref("DateTime"),
        },
        "Append-only deployment audit event.",
    )

    return schemas


def examples():
    box = {"x1": 100, "y1": 200, "x2": 620, "y2": 260, "label": "date_region"}
    return {
        "sample": {
            "schema_version": "v1",
            "sample_id": SMP,
            "image_uri": "s3://dateloop-samples/samples/sha256/" + ("a" * 64) + ".jpg",
            "image_sha256": H1,
            "width": 1920,
            "height": 1080,
            "mime": "image/jpeg",
            "source": "initial_self_capture",
            "source_ref": None,
            "group_id": "pkg_2026_11_batch_a",
            "split": "train",
            "privacy_flags": [],
            "created_at": CREATED,
        },
        "annotation": {
            "schema_version": "v1",
            "annotation_id": ANN,
            "sample_id": SMP,
            "boxes": [box],
            "ocr": [
                {
                    "box_index": 0,
                    "raw_text": "2026.11.04",
                    "normalized_text": "2026-11-04",
                    "normalize_rule_version": "date-norm-v1",
                    "null_reason": None,
                    "confidence": 0.98,
                }
            ],
            "annotator_id": "anon_7f3c",
            "origin": "manual",
            "preannotation_snapshot_id": None,
            "review_status": "accepted",
            "label_config_version": "ls-date-v1",
            "duration_sec": 12.5,
            "annotation_sha256": H2,
            "created_at": CREATED,
        },
        "dataset_version": {
            "schema_version": "v1",
            "dataset_id": DS,
            "dataset_alias": "expdate-v0-2026-11",
            "parent_dataset_id": None,
            "manifest_uri": "s3://dateloop-datasets/" + DS + "/manifest.json",
            "manifest_sha256": H3,
            "candidate_pool_manifest_uri": "s3://dateloop-datasets/" + DS + "/candidate_pool.json",
            "candidate_pool_manifest_sha256": H4,
            "counts": {"total": 100, "train": 70, "val": 15, "locked_test": 10, "candidate_pool": 5},
            "source_composition": {
                "initial_self_capture": 80,
                "public_dataset": 15,
                "online_feedback": 5,
                "synthetic": 0,
            },
            "split_policy_version": "split-v1",
            "label_config_version": "ls-date-v1",
            "frozen": True,
            "created_by": "A",
            "created_at": CREATED,
            "notes": None,
        },
        "manifest": {
            "schema_version": "v1",
            "dataset_id": DS,
            "parent_dataset_id": None,
            "created_at": CREATED,
            "split_policy_version": "split-v1",
            "label_config_version": "ls-date-v1",
            "rows": [
                {
                    "sample_id": SMP,
                    "group_id": "pkg_2026_11_batch_a",
                    "split": "train",
                    "image_uri": "s3://dateloop-samples/samples/sha256/" + ("a" * 64) + ".jpg",
                    "image_sha256": H1,
                    "annotation_id": ANN,
                    "annotation_sha256": H2,
                    "annotation_uri": "s3://dateloop-datasets/" + DS + "/annotations/" + ANN + ".json",
                },
                {
                    "sample_id": "smp_" + U2,
                    "group_id": "pkg_2026_11_batch_b",
                    "split": "val",
                    "image_uri": "s3://dateloop-samples/samples/sha256/" + ("c" * 64) + ".jpg",
                    "image_sha256": "sha256:" + ("c" * 64),
                    "annotation_id": "ann_" + U2,
                    "annotation_sha256": "sha256:" + ("d" * 64),
                    "annotation_uri": "s3://dateloop-datasets/" + DS + "/annotations/ann_" + U2 + ".json",
                },
                {
                    "sample_id": "smp_" + U4,
                    "group_id": "pkg_2026_11_batch_c",
                    "split": "locked_test",
                    "image_uri": "s3://dateloop-samples/samples/sha256/" + ("d" * 64) + ".jpg",
                    "image_sha256": "sha256:" + ("d" * 64),
                    "annotation_id": "ann_" + U4,
                    "annotation_sha256": "sha256:" + ("e" * 64),
                    "annotation_uri": "s3://dateloop-datasets/" + DS + "/annotations/ann_" + U4 + ".json",
                },
            ],
        },
        "candidate_pool": {
            "schema_version": "v1",
            "dataset_id": DS,
            "created_at": CREATED,
            "rows": [
                {
                    "sample_id": SMP,
                    "group_id": "pkg_2026_11_batch_a",
                    "image_uri": "s3://dateloop-samples/samples/sha256/" + ("a" * 64) + ".jpg",
                    "image_sha256": H1,
                    "source": "online_feedback",
                    "source_ref": None,
                    "annotation_id": None,
                    "annotation_sha256": None,
                    "annotation_uri": None,
                    "created_at": CREATED,
                }
            ],
            "notes": "Unlabelled candidate pool; never used for training or admission.",
        },
        "model_version": {
            "schema_version": "v1",
            "model_id": MDL,
            "dataset_id": DS,
            "config_uri": "s3://dateloop-models/" + MDL + "/config.json",
            "config_hash": H4,
            "git_commit": COMMIT,
            "components": [
                {
                    "artifact_id": ART1,
                    "role": "detector",
                    "weights_uri": "s3://dateloop-models/" + MDL + "/detector.pt",
                    "weights_sha256": H5,
                    "framework": "ultralytics",
                    "artifact_format": "pt",
                    "runtime": "ultralytics",
                    "version": "yolov8n",
                    "input_shape": [3, 640, 640],
                    "preprocess": {
                        "version": "yolo-ultralytics-pre-v1",
                        "color_space": "BGR",
                        "color_conversion": "BGR_to_RGB",
                        "resize_mode": "letterbox",
                        "pad_value": 114,
                        "pad_stage": "pixel_domain",
                        "normalize": {
                            "mean": [0, 0, 0],
                            "std": [1, 1, 1],
                            "scale": 0.0039215686,
                        },
                    },
                    "postprocess": {
                        "version": "yolo-ultralytics-post-v1",
                        "decode": "yolo",
                        "coordinate_mapping": "letterbox_to_original",
                    },
                },
                {
                    "artifact_id": ART2,
                    "role": "recognizer",
                    "weights_uri": "s3://dateloop-models/" + MDL + "/ocr_rec.pdparams",
                    "weights_sha256": H6,
                    "framework": "paddleocr",
                    "artifact_format": "pdparams",
                    "runtime": "paddleocr",
                    "version": "PP-OCRv5_mobile_rec",
                    "input_shape": [3, 48, 320],
                    "preprocess": {
                        "version": "ppocrv5-recresize-v1",
                        "color_space": "BGR",
                        "color_conversion": "none",
                        "resize_mode": "RecResizeImg",
                        "pad_value": 0,
                        "pad_stage": "normalized_tensor",
                        "normalize": {
                            "mean": [0.5, 0.5, 0.5],
                            "std": [0.5, 0.5, 0.5],
                            "scale": 0.0039215686,
                        },
                    },
                    "postprocess": {
                        "version": "ppocrv5-ctc-decode-v1",
                        "decode": "ctc",
                        "coordinate_mapping": "none",
                    },
                },
            ],
            "pipeline_version": "v0-yolo-ppocr",
            "val_metrics": {
                "eval_dataset_id": DS,
                "eval_split": "val",
                "sample_count": 120,
                "detection": {"mAP50": 0.82, "mAP50_95": 0.55},
                "ocr": {"exact_match": 0.91, "cer": 0.04},
                "e2e": {"accuracy": 0.88, "definition_version": "e2e-v1"},
            },
            "test_metrics": None,
            "admission": None,
            "latency_ms": {
                "p50_ms": 180,
                "p95_ms": 320,
                "device": "cpu",
                "batch_size": 1,
                "warmup": 5,
                "runs": 30,
            },
            "size_bytes": 25165824,
            "optimization": {
                "kind": "none",
                "source_model_id": None,
                "accuracy_delta": None,
                "notes": "V0 native weights",
            },
            "eval_script_commit": COMMIT,
            "environment_lock_uri": "s3://dateloop-models/" + MDL + "/environment.lock",
            "status": "candidate",
            "created_by": "B",
            "created_at": CREATED,
        },
        "admission_report": {
            "policy_version": "admission-v1",
            "report_uri": "s3://dateloop-models/" + MDL + "/admission_report.json",
            "decision": "passed",
            "evaluated_at": UPDATED,
            "model_id": MDL,
            "dataset_id": DS,
            "component_weights": [
                {"artifact_id": ART1, "weights_sha256": H5},
                {"artifact_id": ART2, "weights_sha256": H6},
            ],
            "metrics": {
                "eval_dataset_id": DS,
                "eval_split": "val",
                "sample_count": 120,
                "detection": {"mAP50": 0.82, "mAP50_95": 0.55},
                "ocr": {"exact_match": 0.91, "cer": 0.04},
                "e2e": {"accuracy": 0.88, "definition_version": "e2e-v1"},
            },
            "checks": {"val_metrics_present": True},
        },
        "admission_policy": {
            "schema_version": "v1",
            "policy_version": "admission-v1",
            "status": "active",
            "min_sample_count": 1,
            "thresholds": {
                "min_detection_map50": 0.5,
                "min_ocr_exact_match": 0.5,
                "max_ocr_cer": 0.1,
                "max_p95_latency_ms": 1000,
                "max_size_bytes": 104857600,
            },
            "description": "Example only; B must supply real validation-set thresholds.",
            "created_at": CREATED,
            "notes": "Do not deploy with this example policy.",
        },
        "prediction_snapshot": {
            "schema_version": "v1",
            "snapshot_id": SNAP,
            "request_id": "req_01J8Z3K4Q5R6S7T8V9W0X1Y2Z3",
            "sample_id": SMP,
            "deployment_id": DEP,
            "model_id": MDL,
            "image_sha256": H1,
            "image_uri": "s3://dateloop-samples/samples/sha256/" + ("a" * 64) + ".jpg",
            "raw_output_uri": "s3://dateloop-snapshots/" + SNAP + "/raw_output.json",
            "parsed_output": {
                "detections": [{"box": box, "label": "date_region", "score": 0.95}],
                "ocr": [
                    {
                        "box_index": 0,
                        "text": "2026.11.04",
                        "normalized_text": "2026-11-04",
                        "score": 0.97,
                    }
                ],
                "normalized_date": "2026-11-04",
                "date_format": "YYYY.MM.DD",
                "parse_status": "success",
                "warnings": [],
            },
            "latency_ms": 210,
            "preprocess_version": "pp-v1",
            "postprocess_version": "post-v1",
            "simulated": False,
            "created_at": CREATED,
        },
        "feedback": {
            "schema_version": "v1",
            "feedback_id": FB,
            "snapshot_id": SNAP,
            "sample_id": SMP,
            "image_sha256": H1,
            "model_id": MDL,
            "deployment_id": DEP,
            "is_correct": False,
            "error_types": ["wrong_character", "glare"],
            "corrected_text": "2026-11-04",
            "corrected_boxes": None,
            "comment": "反光导致 0 被识别成 8",
            "reporter_pseudo_id": "anon_7f3c",
            "report_count": 1,
            "dedup_key": H7,
            "priority": 4.0,
            "status": "pending",
            "ls_task_id": None,
            "created_at": CREATED,
            "updated_at": UPDATED,
        },
        "feedback_correct": {
            "schema_version": "v1",
            "feedback_id": FB2,
            "snapshot_id": SNAP,
            "sample_id": SMP,
            "image_sha256": H1,
            "model_id": MDL,
            "deployment_id": DEP,
            "is_correct": True,
            "error_types": [],
            "corrected_text": None,
            "corrected_boxes": None,
            "comment": None,
            "reporter_pseudo_id": "anon_7f3c",
            "report_count": 1,
            "dedup_key": H5,
            "priority": 0.0,
            "status": "confirmed",
            "ls_task_id": None,
            "created_at": CREATED,
            "updated_at": UPDATED,
        },
        "reannotation_task": {
            "schema_version": "v1",
            "task_link_id": RTASK,
            "feedback_id": FB,
            "ls_project_id": "1",
            "ls_task_id": "1001",
            "external_id": FB,
            "sync_status": "synced",
            "attempts": 1,
            "last_error": None,
            "next_retry_at": None,
            "created_at": CREATED,
            "synced_at": UPDATED,
        },
        "deployment": {
            "schema_version": "v1",
            "deployment_id": DEP,
            "model_id": MDL,
            "status": "active",
            "previous_deployment_id": None,
            "admission_report_uri": "s3://dateloop-models/" + MDL + "/admission_report.json",
            "admission_policy_version": "admission-v1",
            "traffic_ratio": 100,
            "activated_at": UPDATED,
            "operator": "C",
            "reason": "V0 baseline",
            "created_at": CREATED,
        },
        "deployment_event": {
            "schema_version": "v1",
            "event_id": EVT,
            "deployment_id": DEP,
            "event_type": "switch",
            "from_model_id": None,
            "to_model_id": MDL,
            "operator": "C",
            "reason": "V0 baseline",
            "result": "success",
            "created_at": UPDATED,
        },
    }


def openapi_doc():
    def ext(name):
        return {"$ref": "./schemas/" + name + ".schema.json"}

    def array_of(name):
        return {"type": "array", "items": ext(name)}

    def err_response(desc):
        return {
            "description": desc,
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
        }

    inline = {
        "ErrorResponse": {
            "type": "object",
            "additionalProperties": False,
            "required": ["code", "message", "request_id"],
            "properties": {
                "code": {"type": "string"},
                "message": {"type": "string"},
                "details": {"type": "object"},
                "request_id": {"type": "string"},
            },
        },
        "FeedbackCreate": {
            "type": "object",
            "additionalProperties": False,
            "required": ["snapshot_id", "reporter_pseudo_id"],
            "properties": {
                "snapshot_id": {"type": "string"},
                "is_correct": {"type": ["boolean", "null"]},
                "error_types": {"type": "array", "items": {"type": "string"}},
                "corrected_text": {"type": ["string", "null"]},
                "corrected_boxes": {"type": ["array", "null"], "items": {"type": "object"}},
                "comment": {"type": ["string", "null"]},
                "reporter_pseudo_id": {"type": "string"},
            },
            "description": (
                "is_correct=true: empty error_types, persisted as confirmed, no LS task. "
                "false or absent: at least one error_type and normal reannotation flow."
            ),
        },
        "FeedbackReceipt": {
            "type": "object",
            "required": ["feedback_id", "report_count", "status", "priority"],
            "properties": {
                "feedback_id": {"type": "string"},
                "report_count": {"type": "integer", "minimum": 1},
                "status": {"type": "string"},
                "priority": {"type": "number", "minimum": 0},
            },
        },
        "FeedbackStats": {
            "type": "object",
            "properties": {
                "pending": {"type": "integer", "minimum": 0},
                "syncing": {"type": "integer", "minimum": 0},
                "converted": {"type": "integer", "minimum": 0},
                "confirmed": {"type": "integer", "minimum": 0},
                "failed": {"type": "integer", "minimum": 0},
                "rejected": {"type": "integer", "minimum": 0},
                "by_error_type": {"type": "object"},
                "avg_priority": {"type": "number"},
            },
        },
        "SwitchRequest": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "model_id",
                "admission_report_uri",
                "admission_policy_version",
                "operator",
            ],
            "properties": {
                "model_id": {"type": "string"},
                "admission_report_uri": {"type": "string"},
                "admission_policy_version": {"type": "string"},
                "reason": {"type": ["string", "null"]},
                "operator": {"type": "string"},
            },
        },
        "RollbackRequest": {
            "type": "object",
            "additionalProperties": False,
            "required": ["operator"],
            "properties": {
                "target_deployment_id": {"type": ["string", "null"]},
                "reason": {"type": ["string", "null"]},
                "operator": {"type": "string"},
            },
        },
        "Health": {
            "type": "object",
            "required": ["status"],
            "properties": {
                "status": {"type": "string", "enum": ["ok", "degraded"]},
                "version": {"type": "string"},
                "checks": {"type": "object"},
            },
        },
    }

    def op(summary, tags, op_id, responses, security=None, params=None, request_body=None):
        o = {
            "summary": summary,
            "tags": tags,
            "operationId": op_id,
            "responses": responses,
        }
        if security is not None:
            o["security"] = security
        if params:
            o["parameters"] = params
        if request_body:
            o["requestBody"] = request_body
        return o

    id_param = lambda name, prefix: {
        "name": name,
        "in": "path",
        "required": True,
        "schema": {"type": "string", "pattern": "^" + prefix + "_[0-9A-HJKMNP-TV-Z]{26}$"},
    }

    paths = {
        "/health": {
            "get": op("Liveness", ["health"], "health", {
                "200": {"description": "ok", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Health"}}}}
            })
        },
        "/health/ready": {
            "get": op("Readiness (DB/MinIO/model/LS)", ["health"], "health_ready", {
                "200": {"description": "ready", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Health"}}}},
                "503": err_response("not ready"),
            })
        },
        "/api/v1/predict": {
            "post": op("Run inference and write an immutable snapshot", ["inference"], "predict", {
                "201": {"description": "snapshot created", "content": {"application/json": {"schema": ext("prediction_snapshot")}}},
                "422": err_response("invalid input"),
                "503": err_response("model unavailable"),
            }, security=[{"internalBearer": []}], request_body={
                "required": True,
                "content": {
                    "multipart/form-data": {
                        "schema": {
                            "type": "object",
                            "properties": {
                                "file": {"type": "string", "format": "binary"},
                                "sample_id": {"type": "string"},
                                "request_id": {"type": "string"},
                            },
                        }
                    }
                },
            })
        },
        "/api/v1/predictions/{snapshot_id}": {
            "get": op("Read an immutable snapshot", ["inference"], "get_snapshot", {
                "200": {"description": "snapshot", "content": {"application/json": {"schema": ext("prediction_snapshot")}}},
                "404": err_response("snapshot not found"),
            }, security=[{"internalBearer": []}], params=[id_param("snapshot_id", "snap")])
        },
        "/api/v1/feedback": {
            "post": op("Submit or merge feedback", ["feedback"], "create_feedback", {
                "201": {"description": "feedback stored", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/FeedbackReceipt"}}}},
                "409": err_response("duplicate/conflict"),
                "422": err_response("invalid feedback"),
            }, security=[{"internalBearer": []}], params=[{
                "name": "Idempotency-Key",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
            }], request_body={
                "required": True,
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/FeedbackCreate"}}},
            })
        },
        "/api/v1/feedback/{feedback_id}": {
            "get": op("Get feedback state", ["feedback"], "get_feedback", {
                "200": {"description": "feedback", "content": {"application/json": {"schema": ext("feedback")}}},
                "404": err_response("feedback not found"),
            }, security=[{"internalBearer": []}], params=[id_param("feedback_id", "fb")])
        },
        "/api/v1/feedback/stats": {
            "get": op("Feedback statistics", ["feedback"], "feedback_stats", {
                "200": {"description": "stats", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/FeedbackStats"}}}}
            }, security=[{"internalBearer": []}])
        },
        "/api/v1/datasets/publish": {
            "post": op("Publish an immutable dataset version", ["datasets"], "publish_dataset", {
                "201": {"description": "published", "content": {"application/json": {"schema": ext("dataset_version")}}},
                "409": err_response("dataset already exists"),
                "422": err_response("invalid dataset"),
            }, security=[{"internalBearer": []}], request_body={
                "required": True,
                "content": {"application/json": {"schema": ext("dataset_version")}},
            })
        },
        "/api/v1/datasets": {
            "get": op("List dataset versions", ["datasets"], "list_datasets", {
                "200": {"description": "datasets", "content": {"application/json": {"schema": array_of("dataset_version")}}}
            }, security=[{"internalBearer": []}])
        },
        "/api/v1/datasets/{dataset_id}": {
            "get": op("Get dataset version", ["datasets"], "get_dataset", {
                "200": {"description": "dataset", "content": {"application/json": {"schema": ext("dataset_version")}}},
                "404": err_response("dataset not found"),
            }, security=[{"internalBearer": []}], params=[id_param("dataset_id", "ds")])
        },
        "/api/v1/models": {
            "post": op("Register a candidate model version", ["models"], "register_model", {
                "201": {"description": "registered", "content": {"application/json": {"schema": ext("model_version")}}},
                "409": err_response("model already exists"),
                "422": err_response("invalid model"),
            }, security=[{"internalBearer": []}], request_body={
                "required": True,
                "content": {"application/json": {"schema": ext("model_version")}},
            }),
            "get": op("List model versions", ["models"], "list_models", {
                "200": {"description": "models", "content": {"application/json": {"schema": array_of("model_version")}}}
            }, security=[{"internalBearer": []}]),
        },
        "/api/v1/models/{model_id}": {
            "get": op("Get model version (for replay)", ["models"], "get_model", {
                "200": {"description": "model", "content": {"application/json": {"schema": ext("model_version")}}},
                "404": err_response("model not found"),
            }, security=[{"internalBearer": []}], params=[id_param("model_id", "mdl")])
        },
        "/api/v1/deployments/switch": {
            "post": op("Admission check and switch active model", ["deployments"], "switch_deployment", {
                "200": {"description": "switched", "content": {"application/json": {"schema": ext("deployment")}}},
                "409": err_response("admission failed/state conflict"),
                "422": err_response("invalid request"),
            }, security=[{"adminBearer": []}], request_body={
                "required": True,
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/SwitchRequest"}}},
            })
        },
        "/api/v1/deployments/rollback": {
            "post": op("Rollback to previous deployment", ["deployments"], "rollback_deployment", {
                "200": {"description": "rolled back", "content": {"application/json": {"schema": ext("deployment")}}},
                "409": err_response("no rollback target"),
            }, security=[{"adminBearer": []}], request_body={
                "required": True,
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/RollbackRequest"}}},
            })
        },
        "/api/v1/deployments": {
            "get": op("List deployments", ["deployments"], "list_deployments", {
                "200": {"description": "deployments", "content": {"application/json": {"schema": array_of("deployment")}}}
            }, security=[{"adminBearer": []}])
        },
        "/api/v1/deployments/audit": {
            "get": op("List deployment audit events", ["deployments"], "deployment_audit", {
                "200": {"description": "events", "content": {"application/json": {"schema": array_of("deployment_event")}}}
            }, security=[{"adminBearer": []}])
        },
        "/api/v1/media/{token}": {
            "get": op("Signed image stream for Label Studio/browser", ["media"], "get_media", {
                "200": {"description": "image", "content": {"image/*": {"schema": {"type": "string", "format": "binary"}}}},
                "404": err_response("token invalid/expired"),
            }, params=[{"name": "token", "in": "path", "required": True, "schema": {"type": "string"}}])
        },
    }

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "DateLoop API (contract draft)",
            "version": "0.1.0",
            "description": "Draft OpenAPI generated from docs/contracts/data_contract_v1.md. "
                           "The implementation will regenerate this from FastAPI at C-01.",
        },
        "servers": [{"url": "http://localhost:8080", "description": "Local demo"}],
        "tags": [
            {"name": "health"}, {"name": "inference"}, {"name": "feedback"},
            {"name": "datasets"}, {"name": "models"}, {"name": "deployments"}, {"name": "media"},
        ],
        "components": {
            "securitySchemes": {
                "internalBearer": {"type": "http", "scheme": "bearer"},
                "adminBearer": {"type": "http", "scheme": "bearer"},
            },
            "schemas": inline,
        },
        "paths": paths,
        "x-contract-status": "draft",
        "x-generated-by": "scripts/generate_contracts.py",
    }


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    common = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_URI + "common.schema.json",
        "title": "DateLoop Common Types",
        "type": "object",
        "$defs": common_defs(),
    }
    write_json(SCHEMA_DIR / "common.schema.json", common)

    for name, schema in object_schemas().items():
        write_json(SCHEMA_DIR / (name + ".schema.json"), schema)

    for name, example in examples().items():
        write_json(EXAMPLE_DIR / (name + ".json"), example)

    write_json(OPENAPI_PATH, openapi_doc())
    print("Generated JSON Schemas, examples, and OpenAPI under contracts/")


if __name__ == "__main__":
    main()
