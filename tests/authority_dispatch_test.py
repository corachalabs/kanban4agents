"""Protect local boards when a project opts into a remote authority."""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from kanban4agents import board, cli, profiles, sources, viewer

PROJECT = '[project]\nname = "Atlas"\n'
SQLITE = '[board]\nbackend = "sqlite"\n'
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
    (tmp_path / ".kanban4agents.toml").write_text(PROJECT + SQLITE)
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


@pytest.mark.parametrize(
    "operation", ["board", "profiles", "next", "capabilities", "issue", "create"]
)
def test_missing_board_never_falls_back(tmp_path, local_token, operation):
    config = tmp_path / ".kanban4agents.toml"
    config.write_text(PROJECT + 'provider = "github"\nrepository = "org/repo"\n')
    before = _snapshot(tmp_path)
    request = CREATE if operation == "create" else {"op": operation, "id": 1}
    with (
        patch.object(sqlite3, "connect", side_effect=AssertionError("Local fallback")),
        patch.object(
            sources, "read_issue", side_effect=AssertionError("Network lookup")
        ),
        pytest.raises(ValueError, match=r"Missing \[board\]"),
    ):
        board.run(tmp_path, request, local_token if operation == "create" else None)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize(
    "backend, options, expected",
    [
        ("sqlite", [], {"backend": "sqlite"}),
        (
            "github",
            ["--board-repository", "org/repo", "--board-id", "PVT_example"],
            {"backend": "github", "repository": "org/repo", "board_id": "PVT_example"},
        ),
        (
            "gitlab",
            ["--board-repository", "org/group/repo", "--board-id", "3"],
            {"backend": "gitlab", "repository": "org/group/repo", "board_id": 3},
        ),
    ],
)
def test_init_pins_selected_backend(tmp_path, backend, options, expected):
    args = vars(
        cli.parser().parse_args(
            ["init", "--name", "Atlas", "--backend", backend, *options]
        )
    )
    args.pop("root")
    preview = board.run(tmp_path, args)
    assert not list(tmp_path.iterdir())
    assert profiles.parse(preview["config"])["board"] == expected
    board.run(tmp_path, args, preview["token"])
    assert board.run(tmp_path, {"op": "capabilities"})["board"]["backend"] == backend
    assert not (tmp_path / ".kanban4agents").exists()


def test_init_requires_explicit_backend(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.parser().parse_args(["init", "--name", "Atlas", "--provider", "github"])
    assert exc.value.code == 2
    assert "--backend" in capsys.readouterr().err
    with pytest.raises(ValueError, match="--backend"):
        board.run(tmp_path, {"op": "init", "name": "Atlas"})
    assert not list(tmp_path.iterdir())


def test_remote_init_rejects_missing_board_coordinates(tmp_path):
    request = {
        "op": "init",
        "name": "Atlas",
        "backend": "github",
        "provider": "github",
        "repository": "org/atlas",
    }
    with pytest.raises(ValueError, match="--board-repository"):
        board.run(tmp_path, request)
    assert not list(tmp_path.iterdir())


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
    config.write_text(legacy + SQLITE)
    create = dict(CREATE, issue=7)
    with patch.object(sources, "read_issue", return_value={"number": 7}) as lookup:
        preview = board.run(tmp_path, create)
        config.write_text(legacy + "\n" + SQLITE)
        assert board.run(tmp_path, create) == preview
        board.run(tmp_path, create, preview["token"])
        lookup.assert_not_called()
        assert board.run(tmp_path, {"op": "issue", "id": 7}) == {"number": 7}
        lookup.assert_called_once_with("github", "org/repo", 7)
    config.write_text(legacy)
    with pytest.raises(ValueError, match=r"Missing \[board\]"):
        board.run(tmp_path, create, preview["token"])
    config.write_text(legacy + SQLITE)
    assert board.run(tmp_path, create, preview["token"])["replayed"]
    assert len(board.run(tmp_path, {"op": "show", "id": 1})["history"]) == 1
