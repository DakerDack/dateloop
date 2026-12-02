"""Resolve a ModelVersion's local artifacts from a controlled model directory.

Native inference must never reuse one process-wide weight path for every
model.  For a given ``model_id`` the layout is::

    <NATIVE_MODELS_ROOT>/<model_id>/
        artifact_manifest.json
        artifact_manifest.sha256
        detector/<weights from weights_uri>
        recognizer/<weights from weights_uri>
        pipeline/real_backends.py
        config.json                    # optional

Only paths derived from the ModelVersion's own ``weights_uri`` are accepted;
callers cannot pass arbitrary filesystem paths.  Every resolved path must stay
inside the model directory after symlink resolution.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .base import AdapterNotConfigured

MODEL_ID_RE = re.compile(r"mdl_[0-9A-HJKMNP-TV-Z]{26}")
SHA256_RE = re.compile(r"sha256:[0-9a-f]{64}")
MANIFEST_NAME = "artifact_manifest.json"
MANIFEST_SHA_NAME = "artifact_manifest.sha256"
PIPELINE_DIR = "pipeline"
CONFIG_NAME = "config.json"
REQUIRED_ROLES = ("detector", "recognizer")


@dataclass(frozen=True)
class ModelLayout:
    model_id: str
    model_dir: Path
    artifact_paths: dict[str, Path]
    relative_paths: dict[str, str]
    manifest_path: Path
    manifest_sha256: str
    pipeline_path: Path
    config_path: Path | None


def _safe_relative(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise AdapterNotConfigured("empty model artifact path")
    if "\\" in value or ":" in value:
        raise AdapterNotConfigured("model artifact path must be POSIX and relative")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise AdapterNotConfigured("unsafe model artifact path: %r" % (value,))
    return path.as_posix()


def _relative_from_uri(model_id: str, uri: str, kind: str) -> str:
    """Extract the path below ``.../<model_id>/`` from an S3 artifact URI."""
    if not isinstance(uri, str):
        raise AdapterNotConfigured("%s URI is missing" % kind)
    prefix = re.compile(
        r"s3://[A-Za-z0-9][A-Za-z0-9._-]*/(?:[A-Za-z0-9_./-]+/)?"
        + re.escape(model_id)
        + r"/([A-Za-z0-9_./-]+)"
    )
    match = prefix.fullmatch(uri)
    if not match:
        raise AdapterNotConfigured(
            "%s URI is not under models/%s/" % (kind, model_id)
        )
    return _safe_relative(match.group(1))


def _regular_file(directory: Path, name: str) -> Path:
    path = directory / name
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise AdapterNotConfigured("cannot resolve %s: %s" % (path, exc)) from exc
    try:
        resolved.relative_to(directory.resolve())
    except ValueError as exc:
        raise AdapterNotConfigured("artifact path escapes the model directory") from exc
    if path.is_symlink() or not path.is_file():
        raise AdapterNotConfigured("expected a regular artifact file: %s" % (name,))
    return resolved


def read_expected_manifest_sha(model_dir: Path) -> str:
    path = _regular_file(model_dir, MANIFEST_SHA_NAME)
    text = path.read_text(encoding="ascii").strip().splitlines()
    if len(text) != 1:
        raise AdapterNotConfigured("artifact_manifest.sha256 must contain one digest")
    value = text[0].strip()
    if not value.startswith("sha256:"):
        value = "sha256:" + value
    if SHA256_RE.fullmatch(value) is None:
        raise AdapterNotConfigured("artifact_manifest.sha256 is not a SHA-256 digest")
    return value


def _model_dict(model) -> dict:
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    if isinstance(model, dict):
        return model
    raise AdapterNotConfigured("native adapter requires a ModelVersion or dict")


def _manifest_components(model: dict, manifest: dict, relative_paths: dict[str, str]) -> None:
    if manifest.get("model_id") != model.get("model_id"):
        raise AdapterNotConfigured("artifact manifest model_id mismatch")
    expected_pipeline = model.get("pipeline_version")
    if expected_pipeline and manifest.get("pipeline_version") != expected_pipeline:
        raise AdapterNotConfigured("artifact manifest pipeline_version mismatch")
    entries = {
        item.get("role"): item
        for item in manifest.get("components") or []
        if isinstance(item, dict) and item.get("role") in REQUIRED_ROLES
    }
    if set(entries) != set(REQUIRED_ROLES):
        raise AdapterNotConfigured("artifact manifest lacks detector/recognizer components")
    by_role = {
        component.get("role"): component
        for component in model.get("components") or []
        if isinstance(component, dict)
    }
    for role in REQUIRED_ROLES:
        item, component = entries[role], by_role.get(role) or {}
        if item.get("weights_path") != relative_paths[role]:
            raise AdapterNotConfigured(
                "artifact manifest weights_path mismatch for %s" % role
            )
        if item.get("weights_sha256") != component.get("weights_sha256"):
            raise AdapterNotConfigured(
                "artifact manifest weights_sha256 mismatch for %s" % role
            )


def resolve_model_layout(model, models_root) -> ModelLayout:
    """Resolve one model's immutable local layout; fail closed on any mismatch."""
    model = _model_dict(model)
    model_id = model.get("model_id")
    if not isinstance(model_id, str) or MODEL_ID_RE.fullmatch(model_id) is None:
        raise AdapterNotConfigured("invalid model_id for native layout")

    if not isinstance(models_root, (str, Path)) or not str(models_root).strip():
        raise AdapterNotConfigured("NATIVE_MODELS_ROOT is required for native inference")
    root = Path(models_root).expanduser().resolve()
    model_dir = root / model_id
    if model_dir.is_symlink() or not model_dir.is_dir():
        raise AdapterNotConfigured("model directory is missing or a symlink: %s" % model_id)
    try:
        if model_dir.resolve().parent != root:
            raise AdapterNotConfigured("model directory escapes NATIVE_MODELS_ROOT")
    except OSError as exc:
        raise AdapterNotConfigured("cannot resolve model directory: %s" % exc) from exc

    artifact_paths: dict[str, Path] = {}
    relative_paths: dict[str, str] = {}
    for component in model.get("components") or []:
        role = component.get("role")
        if role not in REQUIRED_ROLES:
            continue
        relative = _relative_from_uri(model_id, component.get("weights_uri"), role)
        artifact_paths[role] = _regular_file(model_dir, relative)
        relative_paths[role] = relative
    missing = [role for role in REQUIRED_ROLES if role not in artifact_paths]
    if missing:
        raise AdapterNotConfigured(
            "model components missing for native layout: " + ", ".join(missing)
        )

    manifest_path = _regular_file(model_dir, MANIFEST_NAME)
    expected_manifest_sha = read_expected_manifest_sha(model_dir)
    raw = manifest_path.read_bytes()
    actual_manifest_sha = "sha256:" + hashlib.sha256(raw).hexdigest()
    if actual_manifest_sha != expected_manifest_sha:
        raise AdapterNotConfigured("artifact manifest SHA-256 mismatch")
    try:
        manifest = json.loads(raw)
    except Exception as exc:
        raise AdapterNotConfigured("artifact manifest is not valid JSON: %s" % str(exc)[:120])
    _manifest_components(model, manifest, relative_paths)

    pipeline_path = model_dir / PIPELINE_DIR
    if pipeline_path.is_symlink() or not pipeline_path.is_dir():
        raise AdapterNotConfigured("model pipeline directory is missing")
    if not (pipeline_path / "real_backends.py").is_file():
        raise AdapterNotConfigured("model pipeline lacks real_backends.py")

    config_path = None
    config_uri = model.get("config_uri")
    if isinstance(config_uri, str) and model_id in config_uri:
        try:
            relative = _relative_from_uri(model_id, config_uri, "config")
            candidate = _regular_file(model_dir, relative)
        except AdapterNotConfigured:
            candidate = None
        if candidate is not None:
            expected = model.get("config_hash")
            actual = "sha256:" + hashlib.sha256(candidate.read_bytes()).hexdigest()
            if expected and actual != expected:
                raise AdapterNotConfigured("model config SHA-256 mismatch")
            config_path = candidate

    return ModelLayout(
        model_id=model_id,
        model_dir=model_dir,
        artifact_paths=artifact_paths,
        relative_paths=relative_paths,
        manifest_path=manifest_path,
        manifest_sha256=expected_manifest_sha,
        pipeline_path=pipeline_path,
        config_path=config_path,
    )
