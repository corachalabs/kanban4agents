"""Verify locked setup in linked worktrees sharing a uv package cache."""

import os
import tomllib
import unittest
from pathlib import Path

from git_fixture import GitFixture


class WorktreeCheck(GitFixture):
    def test_offline_setup_keeps_each_editable_install_local(self):
        # Check the optional shortcut without requiring mise on the runner.
        config = tomllib.loads((self.repo / "mise.toml").read_text(encoding="utf-8"))
        setup = config["tasks"]["setup"]
        self.assertEqual(setup["run"], "uv sync --locked")
        for scope in (config, setup):
            self.assertNotIn("UV_PROJECT_ENVIRONMENT", scope.get("env", {}))

        linked = self.repo.parent / "second worktree"
        self.git("worktree", "add", "--detach", str(linked))
        existing_hook = b"#!/bin/sh\nexit 0\n"
        self.hook.write_bytes(existing_hook)
        self.hook.chmod(0o755)

        # The first setup can populate the cache on a fresh runner.
        self.call("uv", "sync", "--locked")
        self.assertFalse((linked / ".venv").exists())
        self.assertEqual(
            self.call("uv", "cache", "dir"),
            self.call("uv", "cache", "dir", cwd=linked),
        )
        self.call("uv", "sync", "--locked", "--offline", cwd=linked)

        self.assertFalse((self.repo / ".venv").samefile(linked / ".venv"))
        for checkout in (self.repo, linked):
            with self.subTest(checkout=checkout.name):
                self.check_install(checkout)
                self.assertEqual(self.git("status", "--porcelain", cwd=checkout), "")
        self.assertEqual(self.hook.read_bytes(), existing_hook)
        self.assertTrue(os.access(self.hook, os.X_OK))

    def check_install(self, checkout):
        # Probe both installs after the second sync. A uv run could repair one.
        venv = checkout / ".venv"
        scripts = venv / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        output = self.call(
            scripts / f"python{suffix}",
            "-I",
            "-c",
            "import sys, kanban4agents\nprint(sys.prefix)\nprint(kanban4agents.__file__)",
            cwd=checkout,
        )
        prefix, source = output.splitlines()
        self.assertEqual(Path(prefix).resolve(), venv)
        package = checkout / "skills/kanban4agents/scripts/kanban4agents"
        self.assertEqual(Path(source).resolve(), package / "__init__.py")

        # A default sync must not install the local property-testing plugin.
        self.call(
            scripts / f"python{suffix}",
            "-I",
            "-c",
            "from importlib.util import find_spec\nassert find_spec('hypothesis') is None",
            cwd=checkout,
        )

        lock = tomllib.loads((checkout / "uv.lock").read_text(encoding="utf-8"))
        versions = {pkg["name"]: pkg["version"] for pkg in lock["package"]}
        for tool, flag in (
            ("ruff", "--version"),
            ("jscpd", "--version"),
            ("lefthook", "version"),
        ):
            version = self.call(scripts / f"{tool}{suffix}", flag, cwd=checkout)
            self.assertIn(versions[tool], version.split())


if __name__ == "__main__":
    unittest.main()
