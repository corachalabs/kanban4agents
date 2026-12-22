"""Replay a small local board and offline observations without waiting for time."""

import json
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import pytest

from kanban4agents import board, cli, viewer
from kanban4agents.clocks import Event, replay


def _at(hour: int) -> str:
    return f"2026-04-02T{hour:02d}:00:00+00:00"


def _commit(root: Path, **change) -> dict:
    preview = board.run(root, change)
    return board.run(root, change, preview["token"])


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / ".kanban4agents.toml").write_text('[project]\nname="Atlas"\n')
    clock = Mock()
    clock.now.side_effect = [datetime.fromisoformat(_at(i)) for i in range(1, 23)]
    monkeypatch.setattr(board, "datetime", clock)
    _commit(
        tmp_path,
        op="create",
        actor="ai:alex",
        title="Search",
        accept=["Find a match"],
        next="Write a test",
    )
    return tmp_path


def _local(project: Path) -> dict:
    return board.run(project, {"op": "show", "id": 1, "clocks_at": _at(22)})["clocks"]


def _provider(events, *, coverage="complete") -> dict:
    return replay(
        events,
        source="github",
        coverage=coverage,
        observed_at=_at(21),
        evaluated_at=_at(22),
    )


def test_committed_changes_and_provider_observations_agree(project):
    observations = [Event("create", _at(1), 0, frozenset())]
    assert _local(project)["stage_entered_at"] == _at(1)
    # Each row has a local request, a normalized observation and the expected
    # hours of the last advance and entry into the current stage.
    proof = frozenset({"A1"})
    changes = [
        (dict(op="claim"), Event("assigned", _at(2)), None, 1),
        (dict(op="move", stage="Ready"), Event("move", _at(3), 1), 3, 3),
        (
            dict(op="prove", key="A1", proof="Run 7"),
            Event("prove", _at(4), evidence=proof),
            4,
            3,
        ),
        (
            dict(op="prove", key="A1", proof="Run 8"),
            Event("prove", _at(5), evidence=proof),
            4,
            3,
        ),
        (dict(op="plan", priority="P1"), Event("metadata", _at(6)), 4, 3),
        (
            dict(op="handoff", to="human:kim", next="Verify"),
            Event("assigned", _at(7)),
            4,
            3,
        ),
        (dict(op="move", stage="Ready", next="Check"), Event("move", _at(8), 1), 4, 3),
        (dict(op="move", stage="Backlog"), Event("move", _at(9), 0, frozenset()), 4, 9),
        (
            dict(op="prove", key="A1", proof="Run 9"),
            Event("prove", _at(10), evidence=proof),
            10,
            9,
        ),
        (dict(op="move", stage="Ready"), Event("move", _at(11), 1), 11, 11),
        (dict(op="move", stage="Doing"), Event("move", _at(12), 2), 12, 12),
        (dict(op="deliver"), Event("deliver", _at(13)), 13, None),
    ]
    for request, observed, progress, entered in changes:
        owner = board.run(project, {"op": "show", "id": 1})["card"]["owner"]
        _commit(project, id=1, actor=owner or "ai:alex", **request)
        observations.append(observed)
        expected = {
            "last_activity_at": observed.recorded,
            "last_progress_at": _at(progress) if progress else None,
            "stage_entered_at": _at(entered) if entered else None,
            "last_heartbeat_at": None,
            "coverage": "complete",
            "evaluated_at": _at(22),
            "issues": [],
        }
        assert _local(project) == dict(expected, source="local", observed_at=_at(22))
        assert _provider(observations) == dict(
            expected, source="github", observed_at=_at(21)
        )


def test_show_reads_one_snapshot_without_changing_history_or_previews(
    project, monkeypatch, capsys
):
    before = board.run(project, {"op": "show", "id": 1})
    assert "clocks" not in before
    claim = {"op": "claim", "id": 1, "actor": "ai:alex"}
    token = board.run(project, claim)["token"]
    initial = _local(project)
    assert initial["last_progress_at"] is None
    assert viewer.read(project, 1, include_all=False) == before
    assert viewer.view(project) == 0
    assert _local(project) == initial
    assert board.run(project, claim, token)["applied"]
    expected = _local(project)
    assert board.run(project, claim, token)["replayed"]
    assert _local(project) == expected

    monkeypatch.setattr(
        sys,
        "argv",
        ["k4a", "--root", str(project), "show", "1", "--clocks-at", _at(22)],
    )
    capsys.readouterr()
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["clocks"] == expected


@pytest.mark.parametrize(
    "kind",
    [
        "view",
        "portfolio",
        "session_scan",
        "chat",
        "checkout",
        "updated_at",
        "closed",
        "reminder",
    ],
)
def test_passive_observations_do_not_change_any_clock(kind):
    history = [Event("create", _at(1), 0), Event("move", _at(2), 1)]
    assert _provider([*history, Event(kind, _at(20))]) == _provider(history)


@pytest.mark.parametrize("kind", ["check", "target", "metadata", "block", "unblock"])
def test_only_substantive_advances_reset_progress(kind):
    history = [Event("create", _at(1), 0), Event("move", _at(2), 1)]
    observed = _provider([*history, Event(kind, _at(3)), Event("heartbeat", _at(4))])
    assert observed["last_activity_at"] == _at(3)
    assert observed["last_progress_at"] == _at(2)
    assert observed["last_heartbeat_at"] == _at(4)


def test_native_reassignment_without_creation_history():
    timeline = [
        {"event": "unassigned", "created_at": _at(4), "assignee": {"login": "alex"}},
        {"event": "assigned", "created_at": _at(5), "assignee": {"login": "kim"}},
    ]
    result = _provider(Event(item["event"], item["created_at"]) for item in timeline)
    assert result["coverage"] == "partial"
    assert result["last_activity_at"] == _at(5)
    assert result["last_progress_at"] is None
    assert result["stage_entered_at"] is None
    assert result["last_heartbeat_at"] is None


def test_partial_history_cannot_date_an_unseen_move_or_infer_a_new_proof():
    history = [
        Event("create", _at(1), 0, frozenset()),
        Event("assigned", _at(3), 2),
        Event("prove", _at(4)),
        Event("prove", _at(5), evidence=frozenset({"A1"})),
    ]
    result = _provider(history, coverage="partial")
    assert result["last_activity_at"] == _at(5)
    assert result["stage_entered_at"] is None
    assert result["last_progress_at"] is None


def test_tracker_summary_without_history_supplies_no_times():
    tracker = {"state": "closed", "updated_at": _at(18)}
    result = _provider([Event("updated_at", tracker["updated_at"])])
    assert result["coverage"] == "missing"
    assert result["source"] == "github"
    assert result["observed_at"] == _at(21)
    for key in (
        "last_activity_at",
        "last_progress_at",
        "stage_entered_at",
        "last_heartbeat_at",
    ):
        assert result[key] is None


@pytest.mark.parametrize(
    ("timestamp", "issue"),
    [
        (_at(22), "future_timestamp"),
        (_at(1), "clock_skew"),
        ("2026-04-02T08:00:00", "invalid_timestamp"),
        ("unknown", "invalid_timestamp"),
    ],
)
def test_uncertain_proof_time_preserves_stage_and_prevents_false_progress(
    timestamp, issue
):
    keys = frozenset({"A1"})
    history = [
        Event("create", _at(2), 0, frozenset()),
        Event("prove", timestamp, evidence=keys),
    ]
    result = _provider(history)
    assert result["issues"] == [issue]
    assert result["last_activity_at"] is result["last_progress_at"] is None
    assert result["stage_entered_at"] == _at(2)
    assert _provider(history) == result
    history.append(Event("prove", _at(5), evidence=keys))
    assert _provider(history)["last_activity_at"] == _at(5)
    assert _provider(history)["last_progress_at"] is None


def test_equal_instants_with_offsets_use_authority_order():
    history = [
        Event("create", _at(1), 0),
        Event("move", "2026-04-02T04:00:00+03:00", 1),
    ]
    result = _provider(history, coverage="partial")
    assert result["coverage"] == "partial"
    assert result["last_progress_at"] == _at(1)
    assert not result["issues"]


def test_invalid_observation_boundaries_fail_explicitly(project):
    with pytest.raises(ValueError, match="UTC offset"):
        board.run(project, {"op": "show", "id": 1, "clocks_at": "2026-04-02"})
    with pytest.raises(ValueError, match="later than"):
        replay(
            [],
            source="github",
            coverage="missing",
            observed_at=_at(3),
            evaluated_at=_at(2),
        )
