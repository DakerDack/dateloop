"""DateLoop实验产物SHA256完整性核验。"""

import argparse
import hashlib
import hmac
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

REQUIRED_FILES = {
    "dataset_manifest",
    "train_config",
    "model",
    "source_run_metadata",
}


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_evidence(evidence, root):
    root = Path(root).resolve()

    if not isinstance(evidence, dict):
        raise ValueError("证据清单必须是JSON对象")

    if evidence.get("schema_version") != "0.1":
        raise ValueError("不支持的证据清单版本")

    files = evidence.get("files")
    if not isinstance(files, dict):
        raise ValueError("files必须是对象")

    if set(files) != REQUIRED_FILES:
        raise ValueError(
            f"文件类别不完整或存在未知类别: {sorted(files)}"
        )

    verified = {}

    for role in sorted(REQUIRED_FILES):
        item = files[role]

        if not isinstance(item, dict):
            raise ValueError(f"{role}不是有效文件记录")

        relative = item.get("path")
        expected = item.get("sha256")

        if not isinstance(relative, str) or not relative:
            raise ValueError(f"{role}缺少文件路径")

        if not isinstance(expected, str) or not re.fullmatch(
            r"[0-9a-fA-F]{64}", expected
        ):
            raise ValueError(f"{role}的SHA256格式不正确")

        relative_path = Path(relative)

        if relative_path.is_absolute():
            raise ValueError(f"{role}禁止使用绝对路径")

        path = (root / relative_path).resolve()

        if not path.is_relative_to(root):
            raise ValueError(f"{role}路径越过项目根目录")

        if not path.is_file():
            raise FileNotFoundError(f"{role}文件不存在: {path}")

        actual = sha256_file(path)

        if not hmac.compare_digest(
            actual.lower(), expected.lower()
        ):
            raise ValueError(
                f"{role}哈希不匹配: "
                f"expected={expected}, actual={actual}"
            )

        verified[role] = actual

    return verified


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--root", default=str(ROOT))
    args = parser.parse_args()

    with Path(args.evidence).open(encoding="utf-8") as f:
        evidence = json.load(f)

    results = verify_evidence(evidence, args.root)

    for role, digest in results.items():
        print(f"VERIFIED {role}: {digest}")

    print("ARTIFACT INTEGRITY: PASS")


if __name__ == "__main__":
    main()
