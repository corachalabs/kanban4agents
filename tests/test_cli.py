"""End-to-end tests from a clean directory, with no tool-specific environment."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CLITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        origin = Path(__file__).resolve().parents[1] / "skills/kanban4agents"
        self.cli = shutil.copytree(origin, base / "installed") / "scripts" / "kanban.py"
        self.project = base / "unrelated project #1"
        self.project.mkdir()

    def call(self, *args, error=False):
        result = subprocess.run(
            [sys.executable, "-B", str(self.cli), "--root", str(self.project), *args],
            cwd=self.project.parent,
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 1 if error else 0, result.stderr)
        return json.loads(result.stderr if error else result.stdout)

    def commit(self, *args):
        plan = self.call(*args)
        self.assertFalse(plan["applied"])
        confirmed = self.call(*args, "--apply", plan["token"])
        self.assertTrue(confirmed["applied"])
        return confirmed

    def _snapshot(self, *args: str) -> str:
        return subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-S",
                str(self.cli),
                "--root",
                self.project,
                "view",
                *args,
            ],
            text=True,
            timeout=10,
        )

    def test_init_and_board_do_not_import_viewer(self):
        viewer = self.cli.parent / "kanban4agents" / "viewer.py"
        viewer.write_text('raise AssertionError("Unexpected viewer import")\n')
        self.commit("init", "--name", "Atlas", "--backend", "sqlite")
        self.assertEqual(self.call("board")["cards"], [])

    def test_redirected_view_works_without_site_packages(self):
        self.commit(
            "init",
            "--name",
            "Atlas",
            "--backend",
            "sqlite",
            "--provider",
            "github",
            "--repository",
            "owner/atlas",
        )
        self.assertIn("No matching cards", self._snapshot())
        self.assertFalse((self.project / ".kanban4agents").exists())
        self.assertIn("No card #1", self.call("view", "1", error=True)["error"])
        actor = ("--actor", "ai:dev")
        self.commit(
            "create",
            "[bold]Sort[/bold]",
            "--issue",
            "37",
            "--accept",
            "Ascending",
            "--next",
            "Test",
            *actor,
        )
        self.assertIn("Unassigned", self._snapshot())
        self.commit("claim", "1", *actor)
        self.commit("move", "1", "Ready", *actor)
        self.commit("move", "1", "Doing", *actor)
        self.commit("prove", "1", "A1", "Verified with test 9", *actor)
        self.commit("deliver", "1", *actor)
        self.assertNotIn("Sort", self._snapshot())
        self.assertIn("[bold]Sort[/bold]", self._snapshot("--all"))
        detail = self._snapshot("1")
        for expected in [
            "Local card\n  #1",
            "Linked issue\n  #37",
            "Delivered",
            "A1  Ascending",
            "Verified with test 9",
            "Missing checks\n  None",
            "History",
            "ai:dev  deliver",
        ]:
            self.assertIn(expected, detail)
        self.assertNotIn("\x1b", detail)

    def test_init_observes_by_default_with_a_preview_bound_opt_out(self):
        args = ("init", "--name", "Atlas", "--backend", "sqlite")
        observed = self.call(*args)
        self.assertIn('mode = "observe"', observed["config"])
        disabled = self.call(*args, "--staleness", "off")
        self.assertNotIn("[staleness]", disabled["config"])
        self.assertNotEqual(observed["token"], disabled["token"])
        self.call(*args, "--staleness", "off", "--apply", observed["token"], error=True)
        self.assertEqual(list(self.project.iterdir()), [])
        self.commit(*args, "--staleness", "off")
        self.assertNotIn("staleness", self.call("board")["project"])

    def test_inspect_live_thresholds_without_changing_the_card_or_event_log(self):
        self.commit("init", "--name", "Atlas", "--backend", "sqlite")
        path = self.project / ".kanban4agents.toml"
        path.write_text(path.read_text() + '\n[staleness.actors.ai]\nidle_after="5m"\n')
        self.commit(
            "create",
            "Test",
            "--actor",
            "ai:creator",
            "--accept",
            "OK",
            "--next",
            "Plan",
        )
        self.assertEqual(
            self.call("profiles", "--card", "1")["staleness"]["idle_after_seconds"],
            86400,
        )
        self.commit("claim", "1", "--actor", "ai:owner")
        history = self.call("show", "1")
        self.assertEqual(
            self.call("profiles", "--card", "1"),
            {
                "id": 1,
                "profile": "minimal",
                "stage": "Backlog",
                "owner": "ai:owner",
                "staleness": {
                    "mode": "observe",
                    "idle_after_seconds": 300,
                    "stalled_after_seconds": 259200,
                },
            },
        )
        self.assertIn(
            "No card", self.call("profiles", "--card", "2", error=True)["error"]
        )
        self.assertEqual(self.call("show", "1"), history)
        path.write_text(path.read_text().replace('"observe"', '"recover"'))
        self.assertIn("Unsupported", self.call("board", error=True)["error"])

    def test_isolated_installation_and_delivery(self):
        self.commit("init", "--name", "Atlas", "--backend", "sqlite")
        args = ["--actor", "bot:planner"]
        self.commit(
            "create", "Sort", "--accept", "Ascending", "--next", "Add tests", *args
        )
        self.commit(
            "create",
            "Ship",
            "--accept",
            "Verified",
            "--next",
            "Plan",
            "--priority",
            "P0",
            "--depends-on",
            "1",
            *args,
        )
        self.assertEqual(self.call("next")["card"]["title"], "Sort")
        self.commit("claim", "1", *args)
        self.commit("move", "1", "Ready", *args)
        self.commit("move", "1", "Doing", *args)
        self.assertIn("A1", self.call("deliver", "1", *args, error=True)["error"])
        self.commit("prove", "1", "A1", "Ascending order confirmed by test 42", *args)
        self.commit("deliver", "1", *args)
        self.assertEqual(self.call("show", "1")["card"]["outcome"], "Delivered")
        self.assertEqual(self.call("next")["card"]["title"], "Ship")
        self.assertEqual(len(self.call("board", "--all")["cards"]), 2)

    def test_malformed_input_and_unknown_issue_in_local_mode(self):
        self.assertIn("error", self.call("board", error=True))
        self.commit("init", "--name", "Studio", "--backend", "sqlite")
        self.assertIn("error", self.call("issue", "5", error=True))
        self.assertIn(
            "error",
            self.call(
                "create",
                "Blank",
                "--accept",
                " ",
                "--actor",
                "ai:m",
                "--next",
                "Try",
                error=True,
            ),
        )
        self.assertFalse((self.project / ".kanban4agents").exists())
