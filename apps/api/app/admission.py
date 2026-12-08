"""Versioned admission policy loading and validation.

B owns the real validation-set thresholds. This module deliberately rejects
switches while the policy is draft/unconfigured, so a mock or incomplete
report can never become an active deployment.
"""

import json
from pathlib import Path
from typing import Dict, Optional

from .schemas import AdmissionPolicy, ModelVersion


class AdmissionPolicyError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class AdmissionPolicyLoadError(Exception):
    pass


def _resolve(path_value: str) -> Path:
    path = Path(path_value)
    if path.is_absolute():
        return path
    # Prefer the repository root when running from source; fall back to CWD
    # when the API image mounts /app/configs.
    repo_root = Path(__file__).resolve().parents[3]
    candidate = repo_root / path
    if candidate.exists():
        return candidate
    return Path.cwd() / path


def load_policy(path_value: str) -> AdmissionPolicy:
    path = _resolve(path_value)
    if not path.exists():
        raise AdmissionPolicyLoadError("admission policy file not found: " + str(path))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise AdmissionPolicyLoadError("cannot read admission policy: " + str(exc))
    try:
        return AdmissionPolicy.model_validate(raw)
    except Exception as exc:
        raise AdmissionPolicyLoadError("invalid admission policy: " + str(exc)[:300])


def _require_number(value, code, message):
    if value is None:
        raise AdmissionPolicyError(code, message)


def validate_admission(
    policy: AdmissionPolicy,
    request_policy_version: str,
    model: ModelVersion,
    admission_report_uri: str,
    report: Dict,
) -> None:
    """Raise AdmissionPolicyError when a candidate cannot be admitted."""
    if not admission_report_uri:
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "admission report URI is required"
        )
    if request_policy_version != policy.policy_version:
        raise AdmissionPolicyError(
            "ADMISSION_POLICY_MISMATCH",
            "request policy_version does not match the loaded policy",
        )
    if policy.status != "active":
        raise AdmissionPolicyError(
            "ADMISSION_POLICY_UNCONFIGURED",
            "admission policy is " + policy.status + "; configure thresholds before switching",
        )
    _require_number(
        policy.min_sample_count,
        "ADMISSION_POLICY_UNCONFIGURED",
        "min_sample_count is not configured",
    )
    thresholds = policy.thresholds
    _require_number(
        thresholds.min_detection_map50,
        "ADMISSION_POLICY_UNCONFIGURED",
        "min_detection_map50 is not configured",
    )
    _require_number(
        thresholds.min_ocr_exact_match,
        "ADMISSION_POLICY_UNCONFIGURED",
        "min_ocr_exact_match is not configured",
    )
    _require_number(
        thresholds.max_ocr_cer,
        "ADMISSION_POLICY_UNCONFIGURED",
        "max_ocr_cer is not configured",
    )

    if model.status not in ("candidate", "registered"):
        raise AdmissionPolicyError(
            "MODEL_NOT_CANDIDATE", "model is not a candidate/registered version"
        )

    val = model.val_metrics
    if val.sample_count < int(policy.min_sample_count):
        raise AdmissionPolicyError(
            "ADMISSION_INVALID",
            "val sample_count is below the policy minimum",
        )
    if val.detection is None or val.detection.mAP50 is None:
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "val detection mAP50 is required"
        )
    if val.ocr is None or val.ocr.exact_match is None or val.ocr.cer is None:
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "val OCR exact_match/cer are required"
        )

    if report.get("decision") != "passed":
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "admission decision must be passed"
        )
    if report.get("policy_version") != request_policy_version:
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "admission report policy_version mismatch"
        )
    if report.get("model_id") != model.model_id:
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "admission report model_id mismatch"
        )
    if report.get("dataset_id") != model.dataset_id:
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "admission report dataset_id mismatch"
        )

    metrics = report.get("metrics") or {}
    if metrics.get("eval_split") != "val":
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "admission metrics must use eval_split=val"
        )
    sample_count = int(metrics.get("sample_count", 0))
    if sample_count < int(policy.min_sample_count):
        raise AdmissionPolicyError(
            "ADMISSION_INVALID",
            "admission sample_count is below the policy minimum",
        )

    detection = metrics.get("detection") or {}
    map50 = detection.get("mAP50")
    if map50 is None:
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "admission detection.mAP50 missing"
        )
    if float(map50) < thresholds.min_detection_map50:
        raise AdmissionPolicyError(
            "ADMISSION_BELOW_THRESHOLD",
            "detection mAP50 is below the policy threshold",
        )

    ocr = metrics.get("ocr") or {}
    exact_match = ocr.get("exact_match")
    cer = ocr.get("cer")
    if exact_match is None or cer is None:
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "admission OCR metrics missing"
        )
    if float(exact_match) < thresholds.min_ocr_exact_match:
        raise AdmissionPolicyError(
            "ADMISSION_BELOW_THRESHOLD",
            "OCR exact_match is below the policy threshold",
        )
    if float(cer) > thresholds.max_ocr_cer:
        raise AdmissionPolicyError(
            "ADMISSION_BELOW_THRESHOLD",
            "OCR CER is above the policy threshold",
        )

    if thresholds.max_p95_latency_ms is not None:
        if model.latency_ms is None:
            raise AdmissionPolicyError(
                "ADMISSION_INVALID", "latency is required by the policy"
            )
        if model.latency_ms.p95_ms > thresholds.max_p95_latency_ms:
            raise AdmissionPolicyError(
                "ADMISSION_BELOW_THRESHOLD",
                "p95 latency is above the policy threshold",
            )
    if thresholds.max_size_bytes is not None:
        if model.size_bytes is None or model.size_bytes > thresholds.max_size_bytes:
            raise AdmissionPolicyError(
                "ADMISSION_BELOW_THRESHOLD",
                "model size is above the policy threshold",
            )

    expected = {component.artifact_id: component.weights_sha256 for component in model.components}
    reported = {
        item.get("artifact_id"): item.get("weights_sha256")
        for item in (report.get("component_weights") or [])
    }
    if reported != expected:
        raise AdmissionPolicyError(
            "ADMISSION_INVALID", "admission component weights mismatch"
        )
