"""Run with the optional tui extra. All sessions use temporary local boards."""

from unittest import IsolatedAsyncioTestCase, skipUnless
from importlib.util import find_spec
from pathlib import Path
import tempfile

from kanban4agents import board

if find_spec("textual"):
    from kanban4agents.tui import CardTable, OptionList, Static, Viewer


@skipUnless(find_spec("textual"), "requires the tui extra")
class NavigationTests(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / ".kanban4agents.toml"
        example = Path(__file__).resolve().parents[1] / "examples/card-types.toml"
        self.config.write_bytes(example.read_bytes())

    def apply(self, op, **options):
        request = dict(op=op, actor="ai:alex", **options)
        token = board.run(self.root, request)["token"]
        board.run(self.root, request, token)

    def create(self, title, **options):
        self.apply(
            "create",
            title=title,
            type="runbook",
            accept=["Describe recovery"],
            next="Test rollback",
            **options,
        )

    def viewer(self):
        return Viewer(self.root, board.run(self.root, {"op": "board"}))

    async def test_table_kanban_details_and_read_only_refresh(self):
        self.create("[red]Rollback[/red]")
        self.apply("claim", id=1)
        self.apply("move", id=1, stage="Draft")
        self.apply("block", id=1, reason="Missing sample", until="Receive it")
        self.create("Guide", priority="P0", depends_on=[1])
        request = dict(op="plan", id=1, actor="ai:alex", next="Ask for sample")
        preview = board.run(self.root, request)
        data = self.root / ".kanban4agents" / "board.sqlite3"
        before = data.read_bytes()
        app = self.viewer()
        async with app.run_test(size=(110, 30)) as pilot:
            self.assertEqual(app.selection(), 2)
            self.assertEqual(app.query_one(CardTable).row_count, 2)
            await pilot.press("down")
            self.assertEqual(app.selection(), 1)
            await pilot.resize_terminal(36, 16)
            await pilot.pause()
            self.assertEqual(app.selection(), 1)
            self.assertIn(
                "[red]Rollback[/red]", app.query_one(CardTable).get_row_at(1)[0].plain
            )
            await pilot.press("tab")
            self.assertEqual(len(app.query(OptionList)), 2)
            self.assertEqual(app.selection(), 1)
            self.assertEqual(app.focused.region.x, 0)
            await pilot.press("left")
            self.assertEqual(app.selection(), 2)
            await pilot.press("right", "enter", "r")
            detail = app.query_one("#detail Static", Static)
            self.assertIn("Missing sample", str(detail.render()))
            self.assertIn("[red]Rollback[/red]", str(detail.render()))
            await pilot.press("escape", "tab", "r")
            self.assertEqual(app.selection(), 1)
            await pilot.press("q")
        self.assertEqual(before, data.read_bytes())
        self.assertTrue(board.run(self.root, request, preview["token"])["applied"])

    async def test_open_card_directly_and_retry_failed_refresh(self):
        self.create("Guide")
        app = Viewer(self.root, board.run(self.root, {"op": "show", "id": 1}))
        async with app.run_test(size=(64, 18)) as pilot:
            self.assertIn("Guide", str(app.query_one("#detail Static").render()))
            config = self.config.read_bytes()
            self.config.write_text("invalid")
            await pilot.press("r")
            self.assertIn("Read failed", str(app.query_one("#keys").render()))
            self.config.write_bytes(config)
            self.apply("plan", id=1, next="Compare the results")
            await pilot.press("r")
            self.assertIn(
                "Compare the results", str(app.query_one("#detail Static").render())
            )
            await pilot.press("escape")
            self.assertEqual(app.selection(), 1)

    async def test_refresh_empty_board_and_keep_selected_card_when_priorities_change(
        self,
    ):
        app = self.viewer()
        async with app.run_test(size=(80, 20)) as pilot:
            self.assertIsNotNone(app.query_one("#empty"))
            self.assertFalse((self.root / ".kanban4agents").exists())
            self.create("First")
            await pilot.press("r")
            self.assertEqual(app.selection(), 1)
            self.create("Urgent", priority="P0")
            await pilot.press("r")
            self.assertEqual(app.selection(), 1)
            await pilot.press("tab", "up")
            self.assertEqual(app.selection(), 2)
            await pilot.resize_terminal(100, 30)
            await pilot.press("tab", "enter")
            self.assertEqual(app.result["card"]["title"], "Urgent")
            await pilot.press("ctrl+c")
