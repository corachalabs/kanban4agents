"""Compare an installed k4a with a standalone copy of the skill, offline."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class InstallationCheck(unittest.TestCase):
    def test_shared_board(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        project = base / "unrelated project #1"
        project.mkdir()
        origin = Path(__file__).resolve().parents[1] / "skills/kanban4agents"
        copy = shutil.copytree(origin, base / "skill")
        script = [sys.executable, "-B", copy / "scripts/kanban.py"]
        installed = [self.executable]

        # A module on the user's search path must not replace the board implementation.
        (base / "board.py").write_text('raise ImportError("unrelated board")\n', encoding="utf-8")
        env = dict(os.environ, PYTHONPATH=str(base))
        help_text = subprocess.check_output([*installed, "--help"], cwd=base, env=env,
                                            text=True, timeout=10)
        self.assertIn("--root", help_text)

        def call(command, *args, error=False):
            result = subprocess.run(
                [*command, "--root", project, *args], cwd=base, env=env,
                text=True, capture_output=True, timeout=10,
            )
            self.assertEqual(result.returncode, 1 if error else 0, result.stderr)
            self.assertEqual(result.stdout if error else result.stderr, "")
            return json.loads(result.stderr if error else result.stdout)

        def compare(*args, error=False):
            output = call(installed, *args, error=error)
            self.assertEqual(output, call(script, *args, error=error))
            return output

        init = ("init", "--name", "Atlas", "--profile", "software")
        plan = compare(*init)
        self.assertFalse(plan["applied"])
        self.assertEqual(list(project.iterdir()), [])
        self.assertTrue(call(script, *init, "--apply", plan["token"])["applied"])

        create = ("create", "Sort", "--actor", "bot:planner", "--accept", "Ascending",
                  "--next", "Add tests")
        plan = call(script, *create)
        self.assertFalse(plan["applied"])
        self.assertEqual(plan, call(installed, *create))
        self.assertIn("error", compare(*create, "--apply", "invalid", error=True))
        self.assertFalse((project / ".kanban4agents").exists())
        receipt = call(installed, *create, "--apply", plan["token"])
        self.assertTrue(receipt["applied"])
        self.assertEqual(receipt["card"], plan["card"])
        self.assertEqual(compare("board")["cards"], [receipt["card"]])
        self.assertEqual(compare("show", "1")["card"], receipt["card"])
        self.assertEqual(compare("next")["card"], receipt["card"])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 tests/check_install.py /path/to/k4a")
    InstallationCheck.executable = Path(sys.argv.pop()).resolve(strict=True)
    unittest.main()
