"""One board per configuration with permissions scoped to the current process."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from kanban4agents import authority, board, cli, profiles

PROJECT = '[project]\nname = "Atlas"\n'
SQLITE = '[board]\nbackend = "sqlite"\n'
LOCAL = PROJECT + SQLITE
GITHUB = '[board]\nbackend = "github"\nrepository = "Team/Atlas"\nboard_id = "PVT_A"\n'
GITLAB = '[board]\nbackend = "gitlab"\nrepository = "team/apps/atlas"\nboard_id = 7\n'
OPERATIONS = {"read", "write", "assignment", "dependency", "history", "concurrency"}


def _inspect(root: Path) -> dict:
    return board.run(root, {"op": "capabilities"})


@pytest.mark.parametrize(
    "section",
    [
        "board = true",
        "[board]",
        '[board]\nbackend = "unknown"',
        '[board]\nbackend = "sqlite"\nrepository = "team/atlas"',
        '[board]\nbackend = "github"\nboard_id = "PVT_A"',
        '[board]\nbackend = "gitlab"\nrepository = "team/atlas"',
        GITHUB + 'host = "example.org"',
        GITHUB + 'backend = "sqlite"',
        GITHUB.replace("Team/Atlas", "team/../other"),
        GITHUB.replace('"PVT_A"', "7"),
        GITHUB.replace("PVT_A", "PVTI_item"),
        GITHUB.replace("PVT_A", "7"),
        GITLAB.replace("= 7", "= true"),
        GITLAB.replace("= 7", "= 0"),
        GITLAB.replace("= 7", '= "7"'),
    ],
)
def test_reject_ambiguous_or_incomplete_boards(section):
    with pytest.raises(ValueError):
        profiles.parse('project.name = "Atlas"\n' + section)


def test_same_local_number_has_separate_identity_and_permissions(tmp_path):
    other = tmp_path / "second"
    other.mkdir()
    for root in (tmp_path, other):
        (root / ".kanban4agents.toml").write_text(LOCAL)
    first = _inspect(tmp_path)
    assert first["principal"]
    assert str(tmp_path) not in json.dumps(first)
    assert first["operations"] == dict.fromkeys(OPERATIONS, "available")
    assert _inspect(tmp_path / ".") == first
    with patch.object(authority, "_allowed", return_value=False):
        second = _inspect(other)
    assert second["operations"]["read"] == "available"
    assert second["operations"]["write"] == "denied"
    one = authority.card_reference(first["board"], 1)
    two = authority.card_reference(second["board"], 1)
    assert one["card_id"] == two["card_id"] == 1
    assert one["board"] != two["board"]
    assert not (tmp_path / ".kanban4agents").exists()
    assert not (other / ".kanban4agents").exists()


def test_github_issue_is_independent_of_project_membership(tmp_path):
    first = authority.identity(tmp_path, profiles.parse(PROJECT + GITHUB))
    second = authority.identity(
        tmp_path, profiles.parse(PROJECT + GITHUB.replace("PVT_A", "PVT_B"))
    )
    a = authority.card_reference(first, 1, item_id="PVTI_one")
    b = authority.card_reference(second, 1, item_id="PVTI_two")
    assert (
        a["issue"]
        == b["issue"]
        == {"host": "github.com", "repository": "team/atlas", "number": 1}
    )
    assert a["board"] != b["board"]
    assert a["item_id"] != b["item_id"]
    assert "card_id" not in a
    assert authority.card_reference(first, 1)["item_id"] is None
    with pytest.raises(ValueError):
        authority.card_reference(first, 1, item_id="PVT_A")


def test_gitlab_identity_is_scoped_to_project_and_board(tmp_path):
    config = profiles.parse(PROJECT + GITLAB)
    identity = authority.identity(tmp_path, config)
    ref = authority.card_reference(identity, 1)
    assert ref["board"]["board_id"] == 7
    assert ref["issue"] == {
        "host": "gitlab.com",
        "repository": "team/apps/atlas",
        "number": 1,
    }
    with pytest.raises(ValueError):
        authority.card_reference(identity, 1, item_id="PVTI_other")
    with pytest.raises(ValueError):
        authority.card_reference(identity, number=True)


@pytest.mark.parametrize("section, backend", [(GITHUB, "github"), (GITLAB, "gitlab")])
def test_remote_capabilities_cli_does_not_infer_access(
    tmp_path, monkeypatch, capsys, section, backend
):
    (tmp_path / ".kanban4agents.toml").write_text(PROJECT + section)
    monkeypatch.setattr(sys, "argv", ["k4a", "--root", str(tmp_path), "capabilities"])
    with patch(
        "subprocess.run", side_effect=AssertionError("Unexpected provider call")
    ):
        assert cli.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["board"]["backend"] == backend
    assert report["principal"] is None
    assert report["operations"] == dict.fromkeys(OPERATIONS, "unsupported")
    assert not (tmp_path / ".kanban4agents").exists()


@pytest.mark.parametrize("section", [SQLITE, GITHUB, GITLAB])
def test_session_and_issue_access_do_not_select_or_authorize_a_board(
    tmp_path, monkeypatch, section
):
    path = tmp_path / ".kanban4agents.toml"
    path.write_text(PROJECT + section)
    initial = _inspect(tmp_path)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "sessions"))
    path.write_text(
        PROJECT + 'provider = "github"\nrepository = "team/atlas"\n' + section
    )
    assert _inspect(tmp_path) == initial
    assert board.run(tmp_path, {"op": "profiles"})["default"]["profile"] == "minimal"


def test_recheck_filesystem_permissions_on_every_call(tmp_path):
    (tmp_path / ".kanban4agents.toml").write_text(LOCAL)
    folder = tmp_path / ".kanban4agents"
    folder.mkdir()
    database = folder / "board.sqlite3"
    database.touch()
    with patch.object(authority, "_allowed", side_effect=[True, False]):
        report = _inspect(tmp_path)
    assert report["operations"] == {
        "read": "available",
        "history": "available",
        "write": "denied",
        "assignment": "denied",
        "dependency": "denied",
        "concurrency": "denied",
    }
    assert _inspect(tmp_path)["operations"]["write"] == "available"
    assert database.read_bytes() == b""


@pytest.mark.parametrize(
    "error, status",
    [
        (PermissionError, "denied"),
        (NotADirectoryError, "unavailable"),
        (OSError, "unknown"),
    ],
)
def test_unobservable_permissions_do_not_grant_access(tmp_path, error, status):
    (tmp_path / ".kanban4agents.toml").write_text(LOCAL)
    with patch.object(authority, "_allowed", side_effect=error):
        assert _inspect(tmp_path)["operations"] == dict.fromkeys(OPERATIONS, status)


def _deny_database(path, *, follow_symlinks=True, original=Path.stat):
    if path.name == "board.sqlite3" and follow_symlinks:
        raise PermissionError
    return original(path, follow_symlinks=follow_symlinks)


def test_unreadable_database_never_looks_like_an_empty_board(tmp_path, monkeypatch):
    (tmp_path / ".kanban4agents.toml").write_text(LOCAL)
    monkeypatch.setattr(Path, "stat", _deny_database)
    assert _inspect(tmp_path)["operations"]["read"] == "denied"
    with pytest.raises(PermissionError):
        board.run(tmp_path, {"op": "board"})


def test_unsafe_ignore_file_blocks_writes_without_hiding_reads(tmp_path):
    (tmp_path / ".kanban4agents.toml").write_text(LOCAL)
    folder = tmp_path / ".kanban4agents"
    folder.mkdir()
    (folder / ".gitignore").symlink_to(tmp_path / "elsewhere")
    operations = _inspect(tmp_path)["operations"]
    assert operations["read"] == "available"
    assert operations["write"] == "unavailable"
