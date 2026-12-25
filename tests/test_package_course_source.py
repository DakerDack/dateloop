"""Synthetic-only tests for source-only course package creation."""
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from package_course_source import make_archive


def invoke(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def fake_repo(tmp_path):
    root = tmp_path / "example_repo"
    root.mkdir()
    invoke(root, "init")
    invoke(root, "config", "user.name", "Test Runner")
    invoke(root, "config", "user.email", "test@example.org")
    files = {
        "README.md": "# Hello\n",
        "apps/api/main.py": "print('ok')\n",
        "tests/test_app.py": "def test_ok(): assert True\n",
        "scripts/example.py": "pass\n",
        "data/raw/image.jpg": "DO_NOT_SHIP",
        "models/weights/best.pt": "DO_NOT_SHIP",
        "deploy/.env": "TOKEN=DO_NOT_SHIP",
        "docs/evidence/IT-64/secret.json": '{"private":"DO_NOT_SHIP"}',
    }
    for name, contents in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
    invoke(root, "add", ".")
    invoke(root, "commit", "-m", "synthetic initial")
    return root


def test_source_package_is_deterministic_and_excludes_private(tmp_path):
    root = fake_repo(tmp_path)
    one, two = tmp_path / "a.zip", tmp_path / "b.zip"
    make_archive(root, one)
    make_archive(root, two)
    assert hashlib.sha256(one.read_bytes()).hexdigest() == hashlib.sha256(two.read_bytes()).hexdigest()
    with zipfile.ZipFile(one) as zf:
        names = set(zf.namelist())
        assert "DateLoop/apps/api/main.py" in names
        assert "DateLoop/README.md" in names
        assert "DateLoop/CODE_ONLY_MANIFEST.json" in names
        assert "DateLoop/deploy/.env" not in names
        assert "DateLoop/data/raw/image.jpg" not in names
        assert "DateLoop/models/weights/best.pt" not in names
        assert "DateLoop/docs/evidence/IT-64/secret.json" not in names
        manifest = json.loads(zf.read("DateLoop/CODE_ONLY_MANIFEST.json"))
        assert manifest["tracked_file_count"] == 4
        assert "git_commit" in manifest


def test_refuse_uncommitted_changes(tmp_path):
    root = fake_repo(tmp_path)
    (root / "README.md").write_text("# modified")
    with pytest.raises(ValueError, match="uncommitted"):
        make_archive(root, tmp_path / "source.zip")


def test_refuse_zip_inside_repo(tmp_path):
    root = fake_repo(tmp_path)
    with pytest.raises(ValueError, match="outside"):
        make_archive(root, root / "source.zip")


def test_refuse_overwrite(tmp_path):
    root = fake_repo(tmp_path)
    target = tmp_path / "source.zip"
    make_archive(root, target)
    with pytest.raises(ValueError, match="overwrite"):
        make_archive(root, target)
