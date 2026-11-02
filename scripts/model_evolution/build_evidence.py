"""根据真实训练元数据自动生成文件完整性证据。"""

import argparse
import hmac
import json
import re
from pathlib import Path

try:
    from .verify_artifacts import sha256_file, verify_evidence
except ImportError:
    from verify_artifacts import sha256_file, verify_evidence


ROOT = Path(__file__).resolve().parents[2]


def project_file(value, root):
    """确保引用的是项目内存在的普通文件。"""
    root = Path(root).resolve()
    value = Path(value)

    path = (
        value.resolve()
        if value.is_absolute()
        else (root / value).resolve()
    )

    if not path.is_relative_to(root):
        raise ValueError("文件位于项目根目录之外")

    if not path.is_file():
        raise FileNotFoundError(path)

    return path


def expected_hash(metadata, *names):
    """从不同训练器的字段中取得原始哈希。"""
    present = [name for name in names if name in metadata]

    if len(present) != 1:
        raise ValueError(
            f"元数据哈希字段缺失或歧义: {names}"
        )

    value = metadata[present[0]]

    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9a-fA-F]{64}", value
    ):
        raise ValueError(f"无效元数据哈希: {present[0]}")

    return value.lower()


def build_evidence(metadata, manifest, config, model, root):
    """验证原始训练记录，再生成证据清单。"""
    root = Path(root).resolve()
    metadata_path = project_file(metadata, root)

    record = json.loads(
        metadata_path.read_text(encoding="utf-8")
    )

    if record.get("status") != "completed":
        raise ValueError("只能处理已完成的训练记录")

    if not record.get("dataset_version"):
        raise ValueError("训练记录缺少数据版本")

    commit = record.get("git_commit")

    if not isinstance(commit, str) or not re.fullmatch(
        r"[0-9a-fA-F]{40}", commit
    ):
        raise ValueError("训练记录缺少完整Git提交ID")

    paths = {
        "dataset_manifest": project_file(manifest, root),
        "train_config": project_file(config, root),
        "model": project_file(model, root),
        "source_run_metadata": metadata_path,
    }

    expected = {
        "dataset_manifest": expected_hash(
            record,
            "dataset_manifest_sha256",
            "manifest_sha256",
        ),
        "train_config": expected_hash(
            record, "config_sha256"
        ),
        "model": expected_hash(
            record,
            "weights_sha256",
            "best_weights_sha256",
        ),
    }

    for role, digest in expected.items():
        actual = sha256_file(paths[role])

        if not hmac.compare_digest(actual, digest):
            raise ValueError(
                f"{role}与训练元数据不一致"
            )

    evidence = {
        "schema_version": "0.1",
        "files": {
            role: {
                "path": str(path.relative_to(root)),
                "sha256": sha256_file(path),
            }
            for role, path in paths.items()
        },
    }

    verify_evidence(evidence, root)

    return evidence


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--output")
    args = parser.parse_args()

    evidence = build_evidence(
        args.metadata,
        args.manifest,
        args.config,
        args.model,
        args.root,
    )

    print("RUN METADATA VERIFICATION: PASS")
    print("ARTIFACT EVIDENCE: PASS")

    if args.output:
        root = Path(args.root).resolve()
        output = Path(args.output)

        output = (
            output.resolve()
            if output.is_absolute()
            else (root / output).resolve()
        )

        if not output.is_relative_to(root):
            raise ValueError("证据输出路径不得超出项目目录")

        output.parent.mkdir(parents=True, exist_ok=True)

        with output.open("x", encoding="utf-8") as f:
            json.dump(
                evidence,
                f,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            f.write("\n")

        print("EVIDENCE SAVED:", output)


if __name__ == "__main__":
    main()
