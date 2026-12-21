"""Verify CLI imports in fresh interpreters without timing assertions."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def scripts(tmp_path: Path) -> Path:
    source = Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts"
    return shutil.copytree(source, tmp_path / "scripts")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / ".kanban4agents.toml").write_text(
        '[project]\nname = "Atlas"\nprovider = "github"\nrepository = "owner/atlas"\n'
        '[board]\nbackend = "sqlite"\n'
    )
    return tmp_path


def _run(scripts: Path, root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "-E", "-S", scripts / "kanban.py", *args],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_help_skips_board(scripts, tmp_path):
    (scripts / "kanban4agents/board.py").write_text(
        'raise AssertionError("Unexpected board import")\n'
    )
    result = _run(scripts, tmp_path, "--help")
    assert result.returncode == 0, result.stderr
    assert "--root" in result.stdout


@pytest.mark.parametrize("command", ["board", "view"])
def test_local_reads_skip_subprocess_with_a_provider(scripts, project, command):
    (scripts / "subprocess.py").write_text(
        'raise AssertionError("Unexpected subprocess import")\n'
    )
    result = _run(scripts, project, command)
    assert result.returncode == 0, result.stderr
    assert not (project / ".kanban4agents").exists()


def test_first_issue_lookup_reports_missing_provider(scripts, project, monkeypatch):
    monkeypatch.setenv("PATH", str(project))
    result = _run(scripts, project, "issue", "1")
    assert result.returncode == 1
    assert result.stdout == ""
    assert json.loads(result.stderr) == {
        "error": "Install gh to read issues from github.com"
    }
