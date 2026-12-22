"""Verify revision checks through the public board and CLI, without providers."""

import json
import shutil
import sys

import pytest

from kanban4agents import board, cli, profiles, viewer, workflow


_PROJECT = """
[project]
name = "Atlas"
profile = "software"
[workflow]
stages = ["Build", "Test"]
"""
_POLICY = '[delivery]\nrevision_checks = ["tests"]\n'
_CREATE = {
    "op": "create",
    "actor": "human:pat",
    "title": "Sort",
    "accept": ["Ascending"],
    "next": "Verify",
}
_OWNER = {"actor": "ai:builder", "id": 1}
_SOURCE = "code.example/team/atlas"
_TARGET = dict(_OWNER, op="target", source=_SOURCE, revision="A")
_CHECK = dict(
    _TARGET,
    op="check",
    key="gate:tests",
    result="passed",
    at="2026-01-02T10:00:00Z",
    command="pytest",
    link="https://ci.example/runs/24",
)
_REVIEW = dict(_OWNER, op="prove", actor="human:pat", key="gate:review", proof="OK")
_DELIVER = dict(_OWNER, op="deliver")
_SHOW = {"op": "show", "id": 1}


def _apply(root, request):
    preview = board.run(root, request)
    receipt = board.run(root, request, preview["token"])
    assert receipt["card"] == preview["card"]
    return receipt["card"]


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".kanban4agents.toml").write_text(_PROJECT + _POLICY)
    _apply(tmp_path, _CREATE)
    _apply(tmp_path, dict(_OWNER, op="claim"))
    _apply(tmp_path, dict(_OWNER, op="move", stage="Test"))
    _apply(tmp_path, dict(_OWNER, op="prove", key="A1", proof="Sorted"))
    return tmp_path


def test_revision_change_failure_and_rerun(project):
    assert _apply(project, _TARGET)["checks"] == {"gate:tests": "missing"}
    assert _apply(project, _CHECK)["checks"] == {"gate:tests": "passing"}
    assert _apply(project, _REVIEW)["missing"] == []
    changed = _apply(project, dict(_TARGET, revision="B"))
    assert changed["checks"] == {"gate:tests": "stale"}
    assert changed["missing"] == ["gate:tests", "gate:review"]
    assert changed["evidence"]["A1"]["proof"] == "Sorted"
    _apply(project, _REVIEW)
    pending = dict(_CHECK, revision="B", result="failed", at="2026-01-02T11:00:00Z")
    assert _apply(project, pending)["checks"]["gate:tests"] == "failed"
    with pytest.raises(ValueError, match="gate:tests"):
        board.run(project, _DELIVER)
    with pytest.raises(ValueError, match="later UTC"):
        board.run(project, dict(_CHECK, revision="B"))
    rerun = dict(_CHECK, revision="B", at="2026-01-02T11:00:00.001+00:00")
    assert _apply(project, rerun)["missing"] == []
    assert _apply(project, _DELIVER)["outcome"] == "Delivered"
    events = [event["request"] for event in board.run(project, _SHOW)["history"]]
    assert [r for r in events if r["op"] == "check"] == [_CHECK, pending, rerun]


@pytest.mark.parametrize(
    ("target", "report", "verdict"),
    [
        (None, {}, "unknown"),
        ("unknown", {}, "unknown"),
        ("A", {"revision": "unknown"}, "unknown"),
        ("A", {"source": "other.example/team/atlas"}, "stale"),
        ("B", {}, "stale"),
        ("A", {"result": "ran"}, "unknown"),
        ("A", {"result": "unknown"}, "unknown"),
    ],
)
def test_unverified_checks_never_deliver(project, target, report, verdict):
    if target:
        _apply(project, dict(_TARGET, revision=target))
    _apply(project, _REVIEW)
    checked = _apply(project, {**_CHECK, **report})
    assert checked["checks"]["gate:tests"] == verdict
    with pytest.raises(ValueError, match="gate:tests"):
        board.run(project, _DELIVER)
    with pytest.raises(ValueError, match="Use check"):
        board.run(project, dict(_OWNER, op="prove", key="gate:tests", proof="Pass"))
    checked["evidence"]["gate:tests"] = {"proof": "Pass", "actor": "ai:builder"}
    assert workflow.missing(checked) == ["gate:tests"]


def test_later_run_without_a_verdict_supersedes_a_pass(project):
    _apply(project, _TARGET)
    _apply(project, _CHECK)
    _apply(project, dict(_CHECK, revision="B", result="failed"))
    assert board.run(project, _SHOW)["card"]["checks"]["gate:tests"] == "passing"
    result = _apply(project, dict(_CHECK, at="2026-01-02T11:00:00Z", result="ran"))
    assert result["checks"]["gate:tests"] == "unknown"


def test_multiple_gates_keep_their_own_results_and_workflow(tmp_path):
    settings = (
        _PROJECT
        + """
[delivery]
revision_checks = ["tests", "lint"]
[profiles.release]
extends = "software"
required = ["Tests", "lint", "review"]
[routing]
ship = "release"
"""
    )
    (tmp_path / ".kanban4agents.toml").write_text(settings)
    rules = board.run(tmp_path, {"op": "profiles"})
    assert rules["default"]["revision_checks"] == ["tests"]
    assert rules["types"]["ship"]["revision_checks"] == ["Tests", "lint"]
    _apply(tmp_path, dict(_CREATE, type="ship"))
    _apply(tmp_path, dict(_OWNER, op="claim"))
    _apply(tmp_path, _TARGET)
    _apply(tmp_path, dict(_CHECK, key="gate:Tests"))
    result = _apply(tmp_path, dict(_CHECK, key="gate:lint", result="failed"))
    assert result["checks"] == {"gate:Tests": "passing", "gate:lint": "failed"}
    assert result["missing"] == ["A1", "gate:lint", "gate:review"]


def test_reports_do_not_grant_review_or_ownership(project):
    with pytest.raises(ValueError, match="revision check"):
        board.run(project, dict(_CHECK, key="gate:review"))
    with pytest.raises(ValueError, match="independent"):
        board.run(project, dict(_REVIEW, actor=_OWNER["actor"]))
    for request in (_CHECK, _TARGET):
        with pytest.raises(ValueError, match="handoff"):
            board.run(project, dict(request, actor="bot:ci"))
    _apply(project, dict(_OWNER, op="block", reason="Waiting", until="Ready"))
    with pytest.raises(ValueError, match="Blocked"):
        board.run(project, _CHECK)


@pytest.mark.parametrize("op", ["plan", "move"])
def test_invalidated_reports_stay_in_history_only(project, op):
    _apply(project, _TARGET)
    token = board.run(project, _CHECK)["token"]
    board.run(project, _CHECK, token)
    if op == "plan":
        _apply(project, dict(_CREATE, title="Prerequisite"))
        _apply(project, dict(_OWNER, op=op, depends_on=[2]))
        _apply(project, dict(_OWNER, op=op, depends_on=[]))
    else:
        _apply(project, dict(_OWNER, op=op, stage="Build"))
    replay = board.run(project, _CHECK, token)
    assert replay["replayed"]
    assert replay["original_snapshot"]["reports"]
    assert replay["card"]["checks"] == {"gate:tests": "missing"}
    assert "reports" not in replay["card"]


def test_shared_records_produce_identical_verdicts(project, tmp_path_factory):
    _apply(project, _TARGET)
    _apply(project, _CHECK)
    _apply(project, _REVIEW)
    other = shutil.copytree(project, tmp_path_factory.mktemp("peer") / "checkout")
    result = board.run(other, _SHOW)
    assert result == board.run(project, _SHOW)
    assert board.run(other, _DELIVER)["card"] == board.run(project, _DELIVER)["card"]
    details = dict(viewer.details(result))
    assert details["Target"] == [f"{_SOURCE} @ A"]
    assert details["Revision checks"] == ["gate:tests  passing"]


def test_existing_board_keeps_text_evidence_and_opts_in_for_new_cards(tmp_path):
    path = tmp_path / ".kanban4agents.toml"
    path.write_text(_PROJECT)
    _apply(tmp_path, _CREATE)
    _apply(tmp_path, dict(_OWNER, op="claim"))
    legacy = _apply(tmp_path, dict(_OWNER, op="prove", key="gate:tests", proof="OK"))
    assert "checks" not in legacy
    path.write_text(_PROJECT + _POLICY)
    assert _apply(tmp_path, dict(_CREATE, title="Other"))["revision_checks"] == [
        "tests"
    ]
    assert board.run(tmp_path, _SHOW)["card"] == legacy
    path.write_text(_PROJECT)
    with pytest.raises(ValueError, match="Configuration differs"):
        board.run(tmp_path, _SHOW)


@pytest.mark.parametrize("labels", ['"unknown"', '"Ｒeview"', '"tests", "TESTS"'])
def test_bad_policy_is_rejected(labels):
    with pytest.raises(ValueError, match="revision_checks"):
        profiles.parse(_PROJECT + f"[delivery]\nrevision_checks = [{labels}]")


@pytest.mark.parametrize(
    "fields",
    [
        {"command": "pytest --token=secret"},
        {"command": "KEY=secret pytest"},
        {"args": ["secret"]},
        {"source": "/tmp/secret"},
        {"link": "https://ci.example/run?token=secret"},
        {"link": "https://me:secret@ci.example/run"},
        {"revision": "HEAD"},
        {"result": ""},
        {"at": "2026-01-02"},
        {"at": "2026-01-02T11:00:00+01:00"},
    ],
)
def test_rejected_fields_never_reach_a_preview_or_event(project, fields):
    path = project / ".kanban4agents/board.sqlite3"
    before = path.read_bytes()
    request = {**_CHECK, **fields}
    for token in (None, board.run(project, _CHECK)["token"]):
        with pytest.raises(ValueError) as error:
            board.run(project, request, token)
        assert "secret" not in str(error.value)
    assert path.read_bytes() == before


def test_cli_records_a_supplied_result_without_running_anything(
    project, monkeypatch, capsys
):
    base = ["k4a", "--root", str(project)]
    source = ["--source", _SOURCE, "--revision", "A", "--actor", "ai:builder"]
    target = vars(cli.parser().parse_args(["target", "1", *source]))
    target.pop("root")
    assert target == _TARGET
    _apply(project, target)
    args = [*base, "check", "1", "gate:tests", *source, "--at", _CHECK["at"]]
    args.extend(["--result", "passed", "--command", "absent-command"])
    monkeypatch.setattr(sys, "argv", args)
    assert cli.main() == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["card"]["reports"][0]["command"] == "absent-command"
    monkeypatch.setattr(sys, "argv", [*args, "--apply", preview["token"]])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["card"] == preview["card"]
