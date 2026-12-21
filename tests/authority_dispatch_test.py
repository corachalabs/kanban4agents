"""Protect local boards when a project opts into a remote authority."""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from kanban4agents import board, sources, viewer

PROJECT = '[project]\nname = "Atlas"\n'
REMOTES = {
    "github": 'repository = "org/repo"\nboard_id = "PVT_example"',
    "gitlab": 'repository = "org/group/repo"\nboard_id = 3',
}
CREATE = {
    "op": "create",
    "title": "Check the queue",
    "actor": "ai:dev",
    "accept": ["Jobs run in order"],
    "next": "Queue two jobs",
}


def _snapshot(root: Path) -> dict[Path, bytes | None]:
    return {
        path.relative_to(root): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


@pytest.fixture(params=["pending", "applied"])
def local_token(tmp_path, request):
    (tmp_path / ".kanban4agents.toml").write_text(PROJECT)
    token = board.run(tmp_path, CREATE)["token"]
    if request.param == "applied":
        board.run(tmp_path, CREATE, token)
    return token


@pytest.fixture(params=tuple(REMOTES))
def remote(tmp_path, local_token, request):
    backend = request.param
    config = f'{PROJECT}\n[board]\nbackend = "{backend}"\n{REMOTES[backend]}\n'
    (tmp_path / ".kanban4agents.toml").write_text(config)
    before = _snapshot(tmp_path)
    with patch.object(sqlite3, "connect", side_effect=AssertionError("Local fallback")):
        yield backend
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize(
    "operation",
    [
        {"op": "board"},
        {"op": "next"},
        {"op": "show", "id": 1},
        {"op": "profiles", "card": 1},
        CREATE,
        {"op": "claim", "actor": "ai:dev", "id": 1},
    ],
)
def test_remote_board_rejects_local_reads_and_previews(tmp_path, remote, operation):
    with pytest.raises(ValueError, match=f"(?i){remote}"):
        board.run(tmp_path, operation)


def test_switch_blocks_local_apply_and_replay(tmp_path, remote, local_token):
    with pytest.raises(ValueError, match=f"(?i){remote}"):
        board.run(tmp_path, CREATE, local_token)


@pytest.mark.parametrize("number", [None, 1])
def test_viewer_never_displays_local_data(tmp_path, remote, number):
    with pytest.raises(ValueError, match=f"(?i){remote}"):
        viewer.read(tmp_path, number, include_all=True)


def test_standalone_view_reports_remote_failure(tmp_path, remote, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    script = root / "skills/kanban4agents/scripts/kanban.py"
    monkeypatch.setenv("PATH", str(tmp_path))
    result = subprocess.run(
        [sys.executable, "-B", "-E", "-S", script, "--root", tmp_path, "view"],
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert remote in json.loads(result.stderr)["error"].lower()


def test_explicit_sqlite_keeps_legacy_previews_history_and_issue_lookup(tmp_path):
    config = tmp_path / ".kanban4agents.toml"
    legacy = PROJECT + 'provider = "github"\nrepository = "org/repo"\n'
    config.write_text(legacy)
    create = dict(CREATE, issue=7)
    with patch.object(sources, "read_issue", return_value={"number": 7}) as lookup:
        preview = board.run(tmp_path, create)
        config.write_text(legacy + '\n[board]\nbackend = "sqlite"\n')
        assert board.run(tmp_path, create) == preview
        board.run(tmp_path, create, preview["token"])
        lookup.assert_not_called()
        assert board.run(tmp_path, {"op": "issue", "id": 7}) == {"number": 7}
        lookup.assert_called_once_with("github", "org/repo", 7)
    config.write_text(legacy)
    assert board.run(tmp_path, create, preview["token"])["replayed"]
    assert len(board.run(tmp_path, {"op": "show", "id": 1})["history"]) == 1
