"""Build disposable Git repositories for the uv integration checks."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class GitFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve() / "scratch repo"
        self.repo.mkdir()
        redirects = {
            "VIRTUAL_ENV",
            "PYTHONPATH",
            "PYTHONHOME",
            "UV_PROJECT",
            "UV_DIRECTORY",
            "UV_PROJECT_ENVIRONMENT",
            "UV_CONFIG_FILE",
        }
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("GIT_", "LEFTHOOK")) and k not in redirects
        }
        self.env.update(
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            UV_PYTHON=getattr(sys, "_base_executable", sys.executable),
            UV_PYTHON_DOWNLOADS="never",
        )
        self.git("init", "--quiet", "--template=")
        self.git("config", "user.name", "Integration Test")
        self.git("config", "user.email", "test@example.invalid")
        for name in (
            ".gitignore",
            ".jscpd.json",
            ".jscpd-baseline.json",
            "pyproject.toml",
            "uv.lock",
            "README.md",
            "LICENSE",
            "lefthook.yml",
            "mise.toml",
        ):
            shutil.copyfile(ROOT / name, self.repo / name)
        for name in ("skills", "tools"):
            shutil.copytree(ROOT / name, self.repo / name)
        self.unrelated = self.repo / "other.py"
        self.unrelated.write_text("other = 0\n")
        self.git("add", ".")
        self.git("commit", "-m", "Prepare fixture")
        self.hook = self.repo / ".git/hooks/pre-commit"
        self.hook.parent.mkdir(exist_ok=True)

    def call(self, *args, cwd=None, fail=False):
        result = subprocess.run(
            args,
            cwd=cwd or self.repo,
            env=self.env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=60,
        )
        self.assertEqual(result.returncode == 0, not fail, result.stdout)
        return result.stdout

    def git(self, *args, **kwargs):
        return self.call("git", *args, **kwargs)
