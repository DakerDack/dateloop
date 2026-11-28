from datetime import datetime
from enum import Enum
from typing import Annotated, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DateLoopModel(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)


# ---------------------------------------------------------------------------
# IDs and scalar aliases
# ---------------------------------------------------------------------------

Sha256 = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
GitCommit = Annotated[str, Field(pattern=r"^[0-9a-f]{7,64}$")]
S3Uri = Annotated[
    str, Field(pattern=r"^s3://[A-Za-z0-9][A-Za-z0-9._-]*/.+$")
]
GroupId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
PseudoId = Annotated[str, Field(pattern=r"^anon_[A-Za-z0-9_-]{4,64}$")]

SampleId = Annotated[str, Field(pattern=r"^smp_[0-9A-HJKMNP-TV-Z]{26}$")]
AnnotationId = Annotated[str, Field(pattern=r"^ann_[0-9A-HJKMNP-TV-Z]{26}$")]
DatasetId = Annotated[str, Field(pattern=r"^ds_[0-9A-HJKMNP-TV-Z]{26}$")]
ModelId = Annotated[str, Field(pattern=r"^mdl_[0-9A-HJKMNP-TV-Z]{26}$")]
ArtifactId = Annotated[str, Field(pattern=r"^art_[0-9A-HJKMNP-TV-Z]{26}$")]
DeploymentId = Annotated[str, Field(pattern=r"^dep_[0-9A-HJKMNP-TV-Z]{26}$")]
SnapshotId = Annotated[str, Field(pattern=r"^snap_[0-9A-HJKMNP-TV-Z]{26}$")]
FeedbackId = Annotated[str, Field(pattern=r"^fb_[0-9A-HJKMNP-TV-Z]{26}$")]
TaskLinkId = Annotated[str, Field(pattern=r"^rtask_[0-9A-HJKMNP-TV-Z]{26}$")]
EventId = Annotated[str, Field(pattern=r"^evt_[0-9A-HJKMNP-TV-Z]{26}$")]


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class Source(str, Enum):
    initial_self_capture = "initial_self_capture"
    public_dataset = "public_dataset"
    online_feedback = "online_feedback"
    synthetic = "synthetic"


class Split(str, Enum):
    train = "train"
    val = "val"
    locked_test = "locked_test"
    candidate_pool = "candidate_pool"


class AnnotatedSplit(str, Enum):
    train = "train"
    val = "val"
    locked_test = "locked_test"


class Mime(str, Enum):
    jpeg = "image/jpeg"
    png = "image/png"
    webp = "image/webp"


class Origin(str, Enum):
    manual = "manual"
    preannotated = "preannotated"


class ReviewStatus(str, Enum):
    pending = "pending"
    accepted = "accepted"
    corrected = "corrected"
    rejected = "rejected"


class BoxLabel(str, Enum):
    date_region = "date_region"
    batch_code = "batch_code"


class ErrorType(str, Enum):
    missed_date_region = "missed_date_region"
    false_positive_region = "false_positive_region"
    box_offset = "box_offset"
    wrong_character = "wrong_character"
    missing_character = "missing_character"
    extra_character = "extra_character"
    format_parse_error = "format_parse_error"
    blur = "blur"
    glare = "glare"
    tilt = "tilt"
    occlusion = "occlusion"
    low_resolution = "low_resolution"
    other = "other"


class FeedbackStatus(str, Enum):
    pending = "pending"
    syncing = "syncing"
    converted = "converted"
    confirmed = "confirmed"
    failed = "failed"
    rejected = "rejected"


class SyncStatus(str, Enum):
    pending = "pending"
    synced = "synced"
    failed = "failed"


class ModelStatus(str, Enum):
    candidate = "candidate"
    registered = "registered"
    retired = "retired"


class DeploymentStatus(str, Enum):
    candidate = "candidate"
    active = "active"
    rolled_back = "rolled_back"
    retired = "retired"


class DeploymentEventType(str, Enum):
    switch = "switch"
    rollback = "rollback"
    health_fail = "health_fail"
    admission_pass = "admission_pass"
    admission_fail = "admission_fail"


class ParseStatus(str, Enum):
    success = "success"
    partial = "partial"
    failed = "failed"


class NullReason(str, Enum):
    no_text = "no_text"
    unreadable = "unreadable"
    out_of_scope = "out_of_scope"
    other = "other"


class OptimizationKind(str, Enum):
    none = "none"
    onnx = "onnx"
    int8 = "int8"
    pruned = "pruned"


class ComponentRole(str, Enum):
    detector = "detector"
    recognizer = "recognizer"


class Framework(str, Enum):
    ultralytics = "ultralytics"
    paddleocr = "paddleocr"
    other = "other"


class ArtifactFormat(str, Enum):
    pt = "pt"
    pdparams = "pdparams"
    onnx = "onnx"
    other = "other"


class Runtime(str, Enum):
    ultralytics = "ultralytics"
    paddleocr = "paddleocr"
    onnxruntime = "onnxruntime"
    other = "other"


class ColorSpace(str, Enum):
    rgb = "RGB"
    bgr = "BGR"


class ResizeMode(str, Enum):
    letterbox = "letterbox"
    rec_resize_img = "RecResizeImg"
    resize = "resize"
    none = "none"


class PadStage(str, Enum):
    pixel_domain = "pixel_domain"
    normalized_tensor = "normalized_tensor"
    none = "none"


class ColorConversion(str, Enum):
    none = "none"
    bgr_to_rgb = "BGR_to_RGB"
    rgb_to_bgr = "RGB_to_BGR"


class DecodeMode(str, Enum):
    yolo = "yolo"
    ctc = "ctc"


class CoordinateMapping(str, Enum):
    letterbox_to_original = "letterbox_to_original"
    none = "none"


class Device(str, Enum):
    cpu = "cpu"
    cuda = "cuda"


# ---------------------------------------------------------------------------
# Common types
# ---------------------------------------------------------------------------

class Box(DateLoopModel):
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)
    x2: float = Field(ge=0)
    y2: float = Field(ge=0)
    label: BoxLabel
    confidence: Optional[float] = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self):
        if not (self.x1 < self.x2 and self.y1 < self.y2):
            raise ValueError("box must satisfy x1 < x2 and y1 < y2")
        return self


class OcrItem(DateLoopModel):
    box_index: int = Field(ge=0)
    raw_text: str
    normalized_text: Optional[str] = None
    normalize_rule_version: str = Field(min_length=1)
    null_reason: Optional[NullReason] = None
    confidence: Optional[float] = Field(default=None, ge=0, le=1)


class Counts(DateLoopModel):
    total: int = Field(ge=0)
    train: int = Field(ge=0)
    val: int = Field(ge=0)
    locked_test: int = Field(ge=0)
    candidate_pool: int = Field(ge=0)


class SourceComposition(DateLoopModel):
    initial_self_capture: int = Field(ge=0)
    public_dataset: int = Field(ge=0)
    online_feedback: int = Field(ge=0)
    synthetic: int = Field(ge=0)


class DetectionMetrics(DateLoopModel):
    mAP50: Optional[float] = Field(default=None, ge=0, le=1)
    mAP50_95: Optional[float] = Field(default=None, ge=0, le=1)


class OcrMetrics(DateLoopModel):
    exact_match: Optional[float] = Field(default=None, ge=0, le=1)
    cer: Optional[float] = Field(default=None, ge=0)


class E2EMetrics(DateLoopModel):
    accuracy: Optional[float] = Field(default=None, ge=0, le=1)
    definition_version: Optional[str] = None


class ValMetrics(DateLoopModel):
    eval_dataset_id: DatasetId
    eval_split: Literal["val"]
    sample_count: int = Field(ge=0)
    detection: Optional[DetectionMetrics] = None
    ocr: Optional[OcrMetrics] = None
    e2e: Optional[E2EMetrics] = None


class TestMetrics(ValMetrics):
    eval_split: Literal["locked_test"]


class AdmissionDetectionMetrics(DateLoopModel):
    mAP50: float = Field(ge=0, le=1)
    mAP50_95: Optional[float] = Field(default=None, ge=0, le=1)


class AdmissionOcrMetrics(DateLoopModel):
    exact_match: float = Field(ge=0, le=1)
    cer: float = Field(ge=0)


class AdmissionMetrics(DateLoopModel):
    eval_dataset_id: DatasetId
    eval_split: Literal["val"]
    sample_count: int = Field(ge=1)
    detection: AdmissionDetectionMetrics
    ocr: AdmissionOcrMetrics
    e2e: Optional[E2EMetrics] = None


class ComponentWeight(DateLoopModel):
    artifact_id: ArtifactId
    weights_sha256: Sha256


class AdmissionReport(DateLoopModel):
    policy_version: str = Field(min_length=1)
    report_uri: S3Uri
    decision: Literal["passed", "failed", "pending"]
    evaluated_at: datetime
    model_id: ModelId
    dataset_id: DatasetId
    component_weights: List[ComponentWeight] = Field(min_length=2, max_length=2)
    metrics: AdmissionMetrics
    checks: Optional[Dict[str, object]] = None

    @model_validator(mode="after")
    def _unique_weights(self):
        artifacts = [item.artifact_id for item in self.component_weights]
        if len(set(artifacts)) != len(artifacts):
            raise ValueError("component_weights must be unique")
        return self


class AdmissionThresholds(DateLoopModel):
    min_detection_map50: Optional[float] = Field(default=None, ge=0, le=1)
    min_ocr_exact_match: Optional[float] = Field(default=None, ge=0, le=1)
    max_ocr_cer: Optional[float] = Field(default=None, ge=0)
    max_p95_latency_ms: Optional[float] = Field(default=None, ge=0)
    max_size_bytes: Optional[int] = Field(default=None, ge=0)


class AdmissionPolicy(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    policy_version: str = Field(min_length=1)
    status: Literal["draft", "active", "retired"]
    min_sample_count: Optional[int] = Field(default=None, ge=1)
    thresholds: AdmissionThresholds
    description: Optional[str] = None
    created_at: datetime
    notes: Optional[str] = None


class Latency(DateLoopModel):
    p50_ms: float = Field(ge=0)
    p95_ms: float = Field(ge=0)
    device: Device
    batch_size: Optional[int] = Field(default=None, ge=1)
    warmup: Optional[int] = Field(default=None, ge=0)
    runs: Optional[int] = Field(default=None, ge=1)


class Normalize(DateLoopModel):
    mean: Optional[List[float]] = None
    std: Optional[List[float]] = None
    scale: Optional[float] = None


class Preprocess(DateLoopModel):
    version: str = Field(min_length=1)
    color_space: Optional[ColorSpace] = None
    color_conversion: Optional[ColorConversion] = None
    resize_mode: Optional[ResizeMode] = None
    pad_value: Optional[float] = None
    pad_stage: Optional[PadStage] = None
    normalize: Optional[Normalize] = None

    @model_validator(mode="after")
    def _pad_stage(self):
        if self.pad_value is not None and self.pad_stage in (None, "none"):
            raise ValueError("pad_value requires pad_stage pixel_domain or normalized_tensor")
        return self


class Postprocess(DateLoopModel):
    version: str = Field(min_length=1)
    decode: Optional[DecodeMode] = None
    coordinate_mapping: Optional[CoordinateMapping] = None


class Component(DateLoopModel):
    artifact_id: ArtifactId
    role: ComponentRole
    weights_uri: S3Uri
    weights_sha256: Sha256
    framework: Framework
    artifact_format: ArtifactFormat
    runtime: Runtime
    version: str = Field(min_length=1)
    input_shape: List[int] = Field(min_length=2, max_length=3)
    preprocess: Preprocess
    postprocess: Postprocess

    @model_validator(mode="after")
    def _positive_shape(self):
        if any(size <= 0 for size in self.input_shape):
            raise ValueError("input_shape values must be positive")
        return self


class Optimization(DateLoopModel):
    kind: OptimizationKind
    source_model_id: Optional[ModelId] = None
    accuracy_delta: Optional[float] = None
    notes: Optional[str] = None


class Detection(DateLoopModel):
    box: Box
    label: BoxLabel
    score: float = Field(ge=0, le=1)


class OcrResult(DateLoopModel):
    box_index: int = Field(ge=0)
    text: str
    normalized_text: Optional[str] = None
    score: Optional[float] = Field(default=None, ge=0, le=1)


class ParsedOutput(DateLoopModel):
    detections: List[Detection]
    ocr: List[OcrResult]
    normalized_date: Optional[str] = None
    date_format: Optional[str] = None
    parse_status: ParseStatus
    warnings: List[str] = Field(default_factory=list)


class ManifestRow(DateLoopModel):
    sample_id: SampleId
    group_id: GroupId
    split: AnnotatedSplit
    image_uri: S3Uri
    image_sha256: Sha256
    annotation_id: AnnotationId
    annotation_sha256: Sha256
    annotation_uri: S3Uri


class CandidatePoolRow(DateLoopModel):
    sample_id: SampleId
    group_id: GroupId
    image_uri: S3Uri
    image_sha256: Sha256
    source: Source
    source_ref: Optional[str] = None
    annotation_id: Optional[AnnotationId] = None
    annotation_sha256: Optional[Sha256] = None
    annotation_uri: Optional[S3Uri] = None
    created_at: Optional[datetime] = None

    @model_validator(mode="after")
    def _annotation_triplet(self):
        if self.annotation_id is not None and (
            self.annotation_sha256 is None or self.annotation_uri is None
        ):
            raise ValueError(
                "annotation_id requires annotation_sha256 and annotation_uri"
            )
        return self


# ---------------------------------------------------------------------------
# Core objects
# ---------------------------------------------------------------------------

class Sample(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    sample_id: SampleId
    image_uri: S3Uri
    image_sha256: Sha256
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    mime: Mime
    source: Source
    source_ref: Optional[str] = None
    group_id: Optional[GroupId] = None
    split: Split
    privacy_flags: List[str] = Field(default_factory=list)
    created_at: datetime


class PreannotationSource(DateLoopModel):
    archive_sha256: Sha256
    annotation_path: str = Field(min_length=1)
    annotation_sha256: Sha256
    record_key: str = Field(min_length=1)


class Annotation(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    annotation_id: AnnotationId
    sample_id: SampleId
    boxes: List[Box]
    ocr: List[OcrItem]
    annotator_id: str = Field(min_length=1)
    origin: Origin
    preannotation_snapshot_id: Optional[SnapshotId] = None
    preannotation_source: Optional[PreannotationSource] = None
    review_status: ReviewStatus
    label_config_version: str = Field(min_length=1)
    duration_sec: Optional[float] = Field(default=None, ge=0)
    annotation_sha256: Sha256
    created_at: datetime

    @model_validator(mode="after")
    def _check(self):
        has_snapshot = self.preannotation_snapshot_id is not None
        has_source = self.preannotation_source is not None
        if self.origin == "preannotated" and has_snapshot == has_source:
            raise ValueError("preannotated annotation requires exactly one snapshot or source")
        if self.origin == "manual" and has_source:
            raise ValueError("preannotation_source requires origin=preannotated")
        for item in self.ocr:
            if item.box_index >= len(self.boxes):
                raise ValueError("ocr.box_index must reference an existing box")
        return self


class DatasetVersion(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    dataset_id: DatasetId
    dataset_alias: Optional[str] = Field(default=None, max_length=128)
    parent_dataset_id: Optional[DatasetId] = None
    manifest_uri: S3Uri
    manifest_sha256: Sha256
    candidate_pool_manifest_uri: Optional[S3Uri] = None
    candidate_pool_manifest_sha256: Optional[Sha256] = None
    counts: Counts
    source_composition: SourceComposition
    split_policy_version: str = Field(min_length=1)
    label_config_version: str = Field(min_length=1)
    frozen: bool
    created_by: str = Field(min_length=1)
    created_at: datetime
    notes: Optional[str] = None

    @model_validator(mode="after")
    def _check(self):
        c = self.counts
        if c.train + c.val + c.locked_test + c.candidate_pool != c.total:
            raise ValueError("counts must sum to total")
        if self.source_composition.initial_self_capture + self.source_composition.public_dataset + self.source_composition.online_feedback + self.source_composition.synthetic != c.total:
            raise ValueError("source_composition must sum to counts.total")
        if self.parent_dataset_id == self.dataset_id:
            raise ValueError("parent_dataset_id must differ from dataset_id")
        return self


class Manifest(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    dataset_id: DatasetId
    parent_dataset_id: Optional[DatasetId] = None
    created_at: datetime
    split_policy_version: str = Field(min_length=1)
    label_config_version: str = Field(min_length=1)
    rows: List[ManifestRow]

    @model_validator(mode="after")
    def _unique_samples_and_groups(self):
        sample_ids = [row.sample_id for row in self.rows]
        if len(set(sample_ids)) != len(sample_ids):
            raise ValueError("sample_id must be unique in a manifest")
        groups = {}
        for row in self.rows:
            groups.setdefault(row.group_id, set()).add(row.split)
        for group_id, splits in groups.items():
            if len(splits) > 1:
                raise ValueError(
                    "group_id must not cross splits: " + group_id
                )
        return self


class CandidatePoolManifest(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    dataset_id: DatasetId
    created_at: datetime
    rows: List[CandidatePoolRow]
    notes: Optional[str] = None


class ModelVersion(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    model_id: ModelId
    dataset_id: DatasetId
    config_uri: S3Uri
    config_hash: Sha256
    git_commit: GitCommit
    components: List[Component] = Field(min_length=2, max_length=2)
    pipeline_version: Optional[str] = None
    val_metrics: ValMetrics
    test_metrics: Optional[TestMetrics] = None
    admission: Optional[AdmissionReport] = None
    latency_ms: Optional[Latency] = None
    size_bytes: Optional[int] = Field(default=None, ge=0)
    optimization: Optional[Optimization] = None
    eval_script_commit: GitCommit
    environment_lock_uri: S3Uri
    status: ModelStatus
    created_by: str = Field(min_length=1)
    created_at: datetime

    @model_validator(mode="after")
    def _check(self):
        roles = [c.role for c in self.components]
        if len(roles) != 2 or set(roles) != {"detector", "recognizer"}:
            raise ValueError("components must be exactly one detector and one recognizer")
        if self.status == "registered":
            if self.admission is None or self.admission.decision != "passed":
                raise ValueError("registered model requires a passed admission report")
        return self


class PredictionSnapshot(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    snapshot_id: SnapshotId
    request_id: str = Field(min_length=1)
    sample_id: Optional[SampleId] = None
    deployment_id: DeploymentId
    model_id: ModelId
    image_sha256: Sha256
    image_uri: S3Uri
    raw_output_uri: S3Uri
    parsed_output: ParsedOutput
    latency_ms: float = Field(ge=0)
    preprocess_version: str = Field(min_length=1)
    postprocess_version: str = Field(min_length=1)
    simulated: bool
    created_at: datetime


class FeedbackCreate(DateLoopModel):
    snapshot_id: SnapshotId
    is_correct: Optional[bool] = None
    error_types: List[ErrorType] = Field(default_factory=list)
    corrected_text: Optional[str] = Field(default=None, max_length=2000)
    corrected_boxes: Optional[List[Box]] = None
    comment: Optional[str] = Field(default=None, max_length=2000)
    reporter_pseudo_id: PseudoId

    @model_validator(mode="after")
    def _verdict(self):
        if len(set(self.error_types)) != len(self.error_types):
            raise ValueError("error_types must be unique")
        if self.is_correct is True:
            if self.error_types:
                raise ValueError("is_correct=true requires empty error_types")
        elif not self.error_types:
            raise ValueError("error feedback requires at least one error_type")
        return self


class Feedback(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    feedback_id: FeedbackId
    snapshot_id: SnapshotId
    sample_id: SampleId
    image_sha256: Sha256
    model_id: ModelId
    deployment_id: DeploymentId
    is_correct: Optional[bool] = None
    error_types: List[ErrorType] = Field(default_factory=list)
    corrected_text: Optional[str] = Field(default=None, max_length=2000)
    corrected_boxes: Optional[List[Box]] = None
    comment: Optional[str] = Field(default=None, max_length=2000)
    reporter_pseudo_id: PseudoId
    report_count: int = Field(ge=1)
    dedup_key: Sha256
    priority: float = Field(ge=0)
    status: FeedbackStatus
    ls_task_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _verdict(self):
        if len(set(self.error_types)) != len(self.error_types):
            raise ValueError("error_types must be unique")
        if self.is_correct is True:
            if self.error_types:
                raise ValueError("is_correct=true requires empty error_types")
            if self.status != "confirmed":
                raise ValueError("is_correct=true requires status=confirmed")
        elif not self.error_types:
            raise ValueError("error feedback requires at least one error_type")
        return self


class ReannotationTask(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    task_link_id: TaskLinkId
    feedback_id: FeedbackId
    ls_project_id: str = Field(min_length=1)
    ls_task_id: Optional[str] = None
    external_id: str = Field(min_length=1)
    sync_status: SyncStatus
    attempts: int = Field(ge=0)
    last_error: Optional[str] = None
    next_retry_at: Optional[datetime] = None
    created_at: datetime
    synced_at: Optional[datetime] = None

    @model_validator(mode="after")
    def _check(self):
        if self.external_id != self.feedback_id:
            raise ValueError("external_id must equal feedback_id")
        if self.sync_status == "synced" and not self.ls_task_id:
            raise ValueError("synced task requires ls_task_id")
        return self


class Deployment(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    deployment_id: DeploymentId
    model_id: ModelId
    status: DeploymentStatus
    previous_deployment_id: Optional[DeploymentId] = None
    admission_report_uri: Optional[S3Uri] = None
    admission_policy_version: Optional[str] = None
    traffic_ratio: float = Field(ge=0, le=100)
    activated_at: Optional[datetime] = None
    operator: str = Field(min_length=1)
    reason: Optional[str] = None
    created_at: datetime

    @model_validator(mode="after")
    def _check(self):
        if self.status == "active" and self.activated_at is None:
            raise ValueError("active deployment requires activated_at")
        return self


class DeploymentEvent(DateLoopModel):
    schema_version: Literal["v1"] = "v1"
    event_id: EventId
    deployment_id: DeploymentId
    event_type: DeploymentEventType
    from_model_id: Optional[ModelId] = None
    to_model_id: Optional[ModelId] = None
    operator: str = Field(min_length=1)
    reason: Optional[str] = None
    result: Literal["success", "failed"]
    created_at: datetime


# ---------------------------------------------------------------------------
# API request/response helpers
# ---------------------------------------------------------------------------

class FeedbackReceipt(DateLoopModel):
    feedback_id: FeedbackId
    report_count: int = Field(ge=1)
    status: FeedbackStatus
    priority: float = Field(ge=0)


class FeedbackStats(DateLoopModel):
    pending: int = 0
    syncing: int = 0
    converted: int = 0
    confirmed: int = 0
    failed: int = 0
    rejected: int = 0
    by_error_type: Dict[str, int] = Field(default_factory=dict)
    avg_priority: float = 0.0


class SwitchRequest(DateLoopModel):
    model_id: ModelId
    admission_report_uri: S3Uri
    admission_policy_version: str = Field(min_length=1)
    reason: Optional[str] = None
    operator: str = Field(min_length=1)


class RollbackRequest(DateLoopModel):
    target_deployment_id: Optional[DeploymentId] = None
    reason: Optional[str] = None
    operator: str = Field(min_length=1)


class Health(DateLoopModel):
    status: str
    version: Optional[str] = None
    checks: Optional[Dict[str, str]] = None


class ErrorResponse(DateLoopModel):
    code: str
    message: str
    details: Dict[str, object] = Field(default_factory=dict)
    request_id: str = ""
