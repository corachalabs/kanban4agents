"""End-to-end tests from a clean directory, with no tool-specific environment."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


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
            cwd=self.project.parent, text=True, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 1 if error else 0, result.stderr)
        return json.loads(result.stderr if error else result.stdout)

    def commit(self, *args):
        plan = self.call(*args)
        self.assertFalse(plan["applied"])
        confirmed = self.call(*args, "--apply", plan["token"])
        self.assertTrue(confirmed["applied"])
        return confirmed

    def test_isolated_installation_and_delivery(self):
        self.commit("init", "--name", "Atlas")
        args = ["--actor", "bot:planner"]
        self.commit("create", "Sort", "--accept", "Ascending", "--next", "Add tests", *args)
        self.commit("create", "Ship", "--accept", "Verified", "--next", "Plan",
                    "--priority", "P0", "--depends-on", "1", *args)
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
        self.commit("init", "--name", "Studio")
        self.assertIn("error", self.call("issue", "5", error=True))
        self.assertIn("error", self.call("create", "Blank", "--accept", " ",
                                         "--actor", "ai:m", "--next", "Try", error=True))
        self.assertFalse((self.project / ".kanban4agents").exists())
