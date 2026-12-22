"""Exercise the optional Textual viewer on temporary local boards."""

import asyncio
from importlib.util import find_spec
from pathlib import Path

import pytest
from kanban4agents import board

HAS_TEXTUAL = find_spec("textual") is not None
pytestmark = pytest.mark.skipif(not HAS_TEXTUAL, reason="requires the tui extra")

if HAS_TEXTUAL:
    from kanban4agents.tui import CardTable, Viewer
    from textual.widgets import OptionList, Static


@pytest.fixture
def project(tmp_path: Path) -> Path:
    example = Path(__file__).resolve().parents[1] / "examples/card-types.toml"
    (tmp_path / ".kanban4agents.toml").write_bytes(example.read_bytes())
    return tmp_path


def _apply(root: Path, op: str, **options) -> None:
    request = {"op": op, "actor": "ai:alex", **options}
    token = board.run(root, request)["token"]
    board.run(root, request, token)


def _create(root: Path, title: str, **options) -> None:
    _apply(
        root,
        "create",
        title=title,
        type="runbook",
        accept=["Describe recovery"],
        next="Test rollback",
        **options,
    )


def test_table_kanban_details_and_read_only_refresh(project):
    _create(project, "[red]Rollback[/red]")
    _apply(project, "claim", id=1)
    _apply(project, "move", id=1, stage="Draft")
    _apply(project, "block", id=1, reason="Missing sample", until="Receive it")
    _create(project, "Guide", priority="P0", depends_on=[1])
    request = {"op": "plan", "id": 1, "actor": "ai:alex", "next": "Ask for sample"}
    preview = board.run(project, request)
    data = project / ".kanban4agents" / "board.sqlite3"
    before = data.read_bytes()
    query = {"op": "show", "id": 1, "clocks_at": "2100-01-01T00:00:00Z"}
    clocks = board.run(project, query)["clocks"]

    asyncio.run(_browse_board(project))

    assert board.run(project, query)["clocks"] == clocks
    assert before == data.read_bytes()
    assert board.run(project, request, preview["token"])["applied"]


async def _browse_board(project: Path) -> None:
    app = Viewer(project, board.run(project, {"op": "board"}))
    async with app.run_test(size=(110, 30)) as pilot:
        assert app.selection() == 2
        table = app.query_one(CardTable)
        assert table.row_count == 2
        assert table.get_row_at(0)[4].plain == "Unassigned"
        await pilot.press("down")
        assert app.selection() == 1
        await pilot.resize_terminal(36, 16)
        await pilot.pause()
        assert app.selection() == 1
        assert "[red]Rollback[/red]" in table.get_row_at(1)[0].plain
        assert "Unassigned" in table.get_row_at(0)[0].plain
        await pilot.press("tab")
        assert len(app.query(OptionList)) == 2
        assert app.selection() == 1
        assert app.focused.region.x == 0
        await pilot.press("left")
        assert app.selection() == 2
        await pilot.press("right", "enter", "r")
        detail = app.query_one("#detail Static", Static)
        assert "Missing sample" in str(detail.render())
        assert "[red]Rollback[/red]" in str(detail.render())
        await pilot.press("escape", "tab", "r")
        assert app.selection() == 1
        await pilot.press("q")


def test_open_card_directly_and_retry_failed_refresh(project):
    _create(project, "Guide")
    asyncio.run(_retry_detail_refresh(project))


async def _retry_detail_refresh(project: Path) -> None:
    app = Viewer(project, board.run(project, {"op": "show", "id": 1}))
    async with app.run_test(size=(64, 18)) as pilot:
        assert "Guide" in str(app.query_one("#detail Static").render())
        config = project / ".kanban4agents.toml"
        before = config.read_bytes()
        config.write_text("invalid", encoding="utf-8")
        await pilot.press("r")
        assert "Read failed" in str(app.query_one("#keys").render())
        config.write_bytes(before)
        _apply(project, "plan", id=1, next="Compare the results")
        await pilot.press("r")
        assert "Compare the results" in str(app.query_one("#detail Static").render())
        await pilot.press("escape")
        assert app.selection() == 1


def test_refresh_empty_board_and_keep_selected_card_when_priorities_change(project):
    asyncio.run(_refresh_after_creation(project))


async def _refresh_after_creation(project: Path) -> None:
    app = Viewer(project, board.run(project, {"op": "board"}))
    async with app.run_test(size=(80, 20)) as pilot:
        assert app.query_one("#empty") is not None
        assert not (project / ".kanban4agents").exists()
        _create(project, "First")
        await pilot.press("r")
        assert app.selection() == 1
        _create(project, "Urgent", priority="P0")
        await pilot.press("r")
        assert app.selection() == 1
        await pilot.press("tab", "up")
        assert app.selection() == 2
        await pilot.resize_terminal(100, 30)
        await pilot.press("tab", "enter")
        assert app.result["card"]["title"] == "Urgent"
        await pilot.press("ctrl+c")
