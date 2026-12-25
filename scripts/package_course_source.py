#!/usr/bin/env python3
"""Build a deterministic, code-only DateLoop course ZIP from clean tracked Git files.

This deliberately excludes raw datasets, models/weights, generated evidence,
private run receipts, env secrets and external dependencies. It does not attest
that models or datasets are downloadable; describe their approved access
separately in the course submission.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

INCLUDE_PREFIXES = (
    "apps/", "services/", "contracts/", "configs/", "scripts/",
    "tests/", "deploy/", "docs/architecture/", "docs/demo/",
)
INCLUDE_FILES = {
    "README.md", "requirements-dev.txt", "pytest.ini",
    "docs/native_adapter_interface.md", "docs/data-sharing.md",
    "docs/course_code_completion_20261226.md",
}
EXCLUDED_PARTS = {
    ".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".venv", ".venv-yolo",
    ".venv-ocr", "private", "secrets", "raw", "datasets", ".env",
}
EXCLUDED_EXTENSIONS = {
    ".pt", ".pth", ".onnx", ".pdparams", ".pdopt", ".pdmodel", ".safetensors",
    ".zip", ".tar", ".gz", ".jpg", ".jpeg", ".png", ".webp", ".sqlite", ".db",
    ".pem", ".key", ".p12",
}
TEXT_OR_CONFIG = {
    ".py", ".md", ".txt", ".yml", ".yaml", ".json", ".toml", ".ini", ".cfg",
    ".html", ".css", ".js", ".ts", ".tsx", ".sh", ".ps1", ".sql", ".xml", ".mmd",
    ".gitignore", ".dockerignore",
}


def fail_unless(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def allowed(relative):
    pure = PurePosixPath(relative)
    if (pure.is_absolute() or ".." in pure.parts or "\\" in relative
            or any(part.lower() in EXCLUDED_PARTS for part in pure.parts)
            or any(part.lower().startswith(".env") for part in pure.parts)
            or pure.suffix.lower() in EXCLUDED_EXTENSIONS):
        return False
    inside = relative in INCLUDE_FILES or relative.startswith(INCLUDE_PREFIXES)
    return inside and (pure.suffix.lower() in TEXT_OR_CONFIG
                       or pure.name in ("Dockerfile", ".gitignore", ".dockerignore"))


def selection(repo):
    repo = repo.resolve(strict=True)
    fail_unless((repo / ".git").exists(), "expected a real Git checkout")
    fail_unless(not git(repo, "status", "--porcelain").strip(),
                "repository has uncommitted or untracked changes; commit or clean before release")
    paths = git(repo, "ls-files", "-z").decode("utf-8").split("\x00")
    files = []
    seen = set()
    for relative in paths:
        if not relative or not allowed(relative):
            continue
        name = relative.casefold()
        fail_unless(name not in seen, "case-insensitive ZIP path collision")
        seen.add(name)
        target = (repo / relative)
        fail_unless(not target.is_symlink() and target.is_file()
                    and target.resolve().is_relative_to(repo),
                    "tracked path is not a regular in-tree file")
        fail_unless(target.stat().st_size <= 4 * 1024 * 1024,
                    "source file too large: " + relative)
        files.append((relative, target))
    files.sort()
    fail_unless(any(name.startswith("apps/") for name, _ in files)
                and any(name.startswith("tests/") for name, _ in files)
                and any(name == "README.md" for name, _ in files),
                "missing core application, tests or README in source selection")
    return files


def make_archive(repo, output):
    repo = repo.resolve(strict=True)
    out = output.resolve()
    fail_unless(not out.is_relative_to(repo),
                "output ZIP must be outside the tracked Git checkout")
    fail_unless(not out.exists(), "refusing to overwrite an existing source ZIP")
    files = selection(repo)
    commit = git(repo, "rev-parse", "HEAD").decode().strip()
    fail_unless(re.fullmatch("[0-9a-f]{40}", commit) is not None,
                "invalid Git commit identity")
    manifest = {
        "schema_version": "dateloop-course-code-only-archive-v1",
        "git_commit": commit, "tracked_file_count": len(files),
        "excluded": "private datasets, test objects, weights, credentials, generated evidence",
        "files": {},
    }
    data = []
    total = 0
    for relative, source in files:
        blob = source.read_bytes()
        total += len(blob)
        # Detect unmistakable credential material in tracked source, not merely
        # variable names such as "token" or "password" used by the app.
        danger = (b"-----BEGIN PRIVATE KEY-----", b"-----BEGIN OPENSSH PRIVATE KEY-----")
        fail_unless(not any(marker in blob for marker in danger),
                    "private key material found in selected source: " + relative)
        fail_unless(total <= 80 * 1024 * 1024, "source archive exceeds 80 MiB")
        manifest["files"][relative] = {
            "sha256": hashlib.sha256(blob).hexdigest(), "bytes": len(blob)
        }
        data.append((relative, blob))
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False,
                                 indent=2, sort_keys=True) + "\n").encode("utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(out, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for relative, blob in data + [("CODE_ONLY_MANIFEST.json", manifest_bytes)]:
                info = zipfile.ZipInfo(
                    filename="DateLoop/" + relative,
                    date_time=(1980, 1, 1, 0, 0, 0),
                )
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(info, blob)
    except Exception:
        out.unlink(missing_ok=True)
        raise
    print("CODE-ONLY ZIP: PASS")
    print("Files:", len(files), "Git commit:", commit)
    print("ZIP SHA256:", hashlib.sha256(out.read_bytes()).hexdigest())
    print("Output:", out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    make_archive(args.repo, args.output)


if __name__ == "__main__":
    main()
