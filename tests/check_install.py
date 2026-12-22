"""Compare the CLI and skill. Only --git installs a tool, in a temporary directory."""

import argparse
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

VIEWER_TIMEOUT_SECONDS = 15
LEGACY_FILES = {
    ".python-version": b"3.9\n",
    "pyproject.toml": (
        b'[project]\nname = "legacy"\nversion = "1"\nrequires-python = "==3.9.*"\n'
    ),
}


def _legacy_project(base: Path) -> Path:
    """Model a pinned application without installing its interpreter."""
    project = base / "unrelated project #1"
    project.mkdir()
    for name, content in LEGACY_FILES.items():
        (project / name).write_bytes(content)
    return project


def _read_terminal(
    process: subprocess.Popen, master: int, quit_key: bytes | None
) -> bytes:
    """Wait for a complete card title before requesting an interactive exit."""
    deadline = time.monotonic() + VIEWER_TIMEOUT_SECONDS
    output = bytearray()
    while time.monotonic() < deadline:
        if select.select([master], [], [], 0.1)[0]:
            output.extend(os.read(master, 65536))
            if quit_key and b"Sort" in output:
                os.write(master, quit_key)
                quit_key = None
        elif process.poll() is not None:
            return bytes(output)
    raise TimeoutError(f"Viewer timed out: {output[-1000:]!r}")


class InstallationCheck(unittest.TestCase):
    def _check_viewer(
        self, command: list[str | Path], project: Path, env: dict[str, str]
    ) -> None:
        # Only the optional POSIX terminal probe needs termios.
        import termios

        args = [*command, "view"]
        plain = subprocess.check_output(args, cwd=project, env=env, timeout=10)
        self.assertIn(b"Sort", plain)
        self.assertNotIn(b"\x1b", plain)

        # A real terminal exercises the installed entry point and terminal cleanup.
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        termios.tcsetwinsize(slave, (32, 120))
        original = termios.tcgetattr(slave)
        quit_key = None
        if self.options.viewer == "tui":
            # Exercise both the quit action and keyboard interruption.
            quit_key = b"q" if len(command) == 1 else b"\x03"
        with subprocess.Popen(
            args,
            cwd=project,
            env=dict(env, TERM="xterm-256color"),
            stdin=slave,
            stdout=slave,
            stderr=slave,
        ) as process:
            try:
                output = _read_terminal(process, master, quit_key)
            finally:
                if process.poll() is None:
                    process.kill()

        self.assertEqual(termios.tcgetattr(slave), original)
        if quit_key:
            self.assertIn(b"Sort", output, output[-1000:])
            self.assertEqual(process.returncode, 0, output[-1000:])
        else:
            self.assertNotEqual(process.returncode, 0)
            self.assertIn(b"kanban4agents[tui]", output)
            self.assertNotIn(b"Traceback", output)

    def install(self, base, project):
        source = (
            f"git+https://github.com/corachalabs/kanban4agents.git@{self.options.git}"
        )
        env = dict(
            os.environ,
            UV_TOOL_DIR=str(base / "tools"),
            UV_TOOL_BIN_DIR=str(base / "bin"),
        )

        def run(*args):
            subprocess.run(args, cwd=project, env=env, check=True, timeout=120)

        run("uvx", "--python", "3.15", "--from", source, "k4a", "--help")
        run("uv", "tool", "install", "--python", "3.15", source)
        return base / "bin" / "k4a", run

    def _check_legacy_project(self, project, script, board):
        if self.options.git:
            launcher = ["uv", "run", "--no-project", "--isolated", "--python", "3.15"]
            output = subprocess.check_output(
                [*launcher, script, "board"], cwd=project, timeout=30
            )
            self.assertEqual(json.loads(output), board)
        for name, content in LEGACY_FILES.items():
            self.assertEqual((project / name).read_bytes(), content)
        self.assertFalse((project / ".venv").exists())
        self.assertFalse((project / "uv.lock").exists())

    def test_shared_board(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        project = _legacy_project(base)
        origin = Path(__file__).resolve().parents[1] / "skills/kanban4agents"
        copy = shutil.copytree(origin, base / "skill")
        script = [sys.executable, "-B", copy / "scripts/kanban.py"]
        if self.options.git:
            executable, run = self.install(base, project)
        else:
            executable = self.options.executable.resolve(strict=True)
        installed = [executable]

        # A module on the user's search path must not replace the board implementation.
        (base / "board.py").write_text(
            'raise ImportError("unrelated board")\n', encoding="utf-8"
        )
        env = dict(os.environ, PYTHONPATH=str(base))
        help_text = subprocess.check_output(
            [*installed, "--help"], cwd=project, env=env, text=True, timeout=10
        )
        self.assertIn("--root", help_text)

        def call(command, *args, error=False):
            result = subprocess.run(
                [*command, "--root", project, *args],
                cwd=base,
                env=env,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, 1 if error else 0, result.stderr)
            self.assertEqual(result.stdout if error else result.stderr, "")
            return json.loads(result.stderr if error else result.stdout)

        def compare(*args, error=False):
            output = call(installed, *args, error=error)
            self.assertEqual(output, call(script, *args, error=error))
            return output

        init = (
            "init",
            "--name",
            "Atlas",
            "--backend",
            "sqlite",
            "--profile",
            "software",
        )
        plan = compare(*init)
        self.assertFalse(plan["applied"])
        self.assertCountEqual((path.name for path in project.iterdir()), LEGACY_FILES)
        self.assertTrue(call(script, *init, "--apply", plan["token"])["applied"])

        create = (
            "create",
            "Sort",
            "--actor",
            "bot:planner",
            "--accept",
            "Ascending",
            "--next",
            "Add tests",
        )
        plan = call(script, *create)
        self.assertFalse(plan["applied"])
        self.assertEqual(plan, call(installed, *create))
        self.assertIn("error", compare(*create, "--apply", "invalid", error=True))
        self.assertFalse((project / ".kanban4agents").exists())
        receipt = call(installed, *create, "--apply", plan["token"])
        self.assertTrue(receipt["applied"])
        self.assertEqual(receipt["card"], plan["card"])
        board = compare("board")
        self.assertEqual(board["cards"], [receipt["card"]])
        self.assertEqual(compare("show", "1")["card"], receipt["card"])
        self.assertEqual(compare("next")["card"], receipt["card"])

        if self.options.viewer:
            for command in (installed, script):
                with self.subTest(command=command):
                    self._check_viewer(command, project, env)
                    self.assertEqual(compare("board"), board)

        if self.options.git:
            run("uv", "tool", "uninstall", "kanban4agents")
            self.assertFalse(executable.exists())
            self.assertEqual(call(script, "board"), board)
        self._check_legacy_project(project, copy / "scripts/kanban.py", board)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("executable", type=Path, nargs="?")
    source.add_argument("--git", metavar="COMMIT")
    parser.add_argument("--viewer", choices=("core", "tui"), help="Test a POSIX TTY")
    InstallationCheck.options = parser.parse_args()
    unittest.main(argv=[sys.argv[0]])
