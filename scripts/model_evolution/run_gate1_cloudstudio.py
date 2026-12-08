"""Cloud Studio entrypoint for B's private A->B formal data Gate 1.

Reads the *existing* B-only MinIO credentials locally, plus A's private
frozen release handoff. Does not print secrets, upload, or download locked_test.
"""
import argparse
import json
import os
from pathlib import Path

try:
    from .gate1_trainval import Gate1Error, minio_from_env, run_gate1
except ImportError:
    from gate1_trainval import Gate1Error, minio_from_env, run_gate1


def read_private_settings(path: Path) -> dict:
    path = path.expanduser()
    if not path.is_file():
        raise FileNotFoundError("private MinIO config is not installed")
    settings = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if ":" in line:
            name, value = line.split(":", 1)
            settings[name.strip()] = value.strip()
    for field in ("Endpoint", "Access key", "Secret key"):
        if not settings.get(field):
            raise Gate1Error("private MinIO configuration is incomplete")
    return settings


def read_private_handoff(path: Path) -> dict:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError("A's authenticated private release handoff is missing")
    obj = json.loads(path.read_text(encoding="utf-8"))
    required = ("dataset_id", "manifest_sha256", "inventory_sha256", "inventory_path")
    if not isinstance(obj, dict) or any(not isinstance(obj.get(k), str)
                                         or not obj[k] for k in required):
        raise Gate1Error("A's handoff must give dataset_id, two SHA-256s, and inventory_path")
    inventory = Path(obj["inventory_path"])
    if not inventory.is_absolute() or not inventory.is_file():
        raise Gate1Error("private inventory_path must point to an existing absolute file")
    return obj


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--handoff", type=Path, required=True)
    p.add_argument("--minio-config", type=Path,
                   default=Path.home() / ".config/dateloop/dateloop_minio_for_B(1).txt")
    p.add_argument("--dest-root", type=Path,
                   default=Path("/workspace/private_dateloop/v0_gate1"))
    p.add_argument("--metadata-only", action="store_true")
    a = p.parse_args(argv)
    try:
        handoff = read_private_handoff(a.handoff)
        settings = read_private_settings(a.minio_config)
        # Only process-local values. Never print/re-export the secret settings.
        os.environ.update({
            "MINIO_ENDPOINT": settings["Endpoint"],
            "MINIO_ACCESS_KEY": settings["Access key"],
            "MINIO_SECRET_KEY": settings["Secret key"],
            "MINIO_SECURE": "true",
        })
        target = (a.dest_root.expanduser().resolve() / handoff["dataset_id"]).resolve()
        repo = Path(__file__).resolve().parents[2]
        if target.is_relative_to(repo):
            raise Gate1Error("private dataset destination must remain outside the Git repository")
        report = run_gate1(
            client=minio_from_env(),
            inventory_path=Path(handoff["inventory_path"]),
            inventory_sha=handoff["inventory_sha256"],
            manifest_sha=handoff["manifest_sha256"],
            dataset_id=handoff["dataset_id"],
            dest=target,
            metadata_only=a.metadata_only,
        )
    except Exception as exc:
        # SDK exceptions may carry host/request info; print only exception type.
        print("B FORMAL GATE 1: FAILED", type(exc).__name__)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] == "passed":
        print("B FORMAL GATE 1: PASS (train/val only)")
    else:
        print("B FORMAL GATE 1: METADATA VERIFIED ONLY (training not authorized)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
