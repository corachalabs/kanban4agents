"""Exercise the opt-in Git hook in disposable repositories with the uv cache."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class HookCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve() / "scratch repo"
        self.repo.mkdir()
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("GIT_", "LEFTHOOK"))
            and k not in ("VIRTUAL_ENV", "UV_PROJECT", "UV_DIRECTORY")
        }
        self.env.update(
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            UV_OFFLINE="1",
            UV_PROJECT_ENVIRONMENT=str(self.repo / ".venv"),
        )
        self.git("init", "--quiet")
        self.git("config", "user.name", "Hook Test")
        self.git("config", "user.email", "test@example.invalid")
        for name in (
            ".gitignore",
            "pyproject.toml",
            "uv.lock",
            "README.md",
            "lefthook.yml",
        ):
            shutil.copyfile(ROOT / name, self.repo / name)
        for name in ("skills", "tools"):
            shutil.copytree(ROOT / name, self.repo / name)
        self.unrelated = self.repo / "other.py"
        self.unrelated.write_text("other = 0\n")
        self.git("add", ".")
        self.git("commit", "-m", "Prepare fixture")
        self.hook = self.repo / ".git/hooks/pre-commit"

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

    def manage(self, action, **kwargs):
        return self.call(
            "uv", "run", "--locked", "python", "tools/hooks.py", action, **kwargs
        )

    def test_only_staged_bytes_reach_black_and_the_commit(self):
        self.manage("install")
        self.hook.chmod(0o644)
        self.manage("install")
        self.assertTrue(os.access(self.hook, os.X_OK))
        self.unrelated.write_text("other=1\n")
        for name in ("-with spaces.py", "sample.pyi"):
            with self.subTest(name=name):
                source = self.repo / name
                source.write_text("value=1\n")
                self.git("add", "--", name)
                source.write_text("value = 2\n")
                before = self.git("write-tree")
                output = self.git("commit", "-m", "Bad index", fail=True)
                self.assertIn("would reformat", output)
                self.assertEqual(self.git("write-tree"), before)
                self.assertEqual(source.read_text(), "value = 2\n")

                self.git("add", "--", name)
                source.write_text("value=3\n")
                self.git("commit", "-m", "Good index")
                self.assertEqual(self.git("show", f"HEAD:{name}"), "value = 2\n")
                self.assertEqual(source.read_text(), "value=3\n")
                self.assertEqual(self.git("show", "HEAD:other.py"), "other = 0\n")
                self.assertEqual(self.unrelated.read_text(), "other=1\n")
        self.manage("uninstall")
        self.assertFalse(self.hook.exists())

    def test_managed_hook_uses_the_linked_index(self):
        linked = self.repo.parent / "linked"
        self.git("worktree", "add", "--detach", str(linked))
        self.manage("install")
        (linked / "other.py").write_text("other=1\n")
        self.git("add", "other.py", cwd=linked)
        output = self.git("commit", "-m", "Unformatted", cwd=linked, fail=True)
        self.assertIn("would reformat", output)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("show", ":other.py", cwd=linked), "other=1\n")
        self.assertEqual(self.git("show", ":other.py"), "other = 0\n")

    def test_conflict_leaves_index_and_worktree_intact(self):
        self.git("switch", "-c", "one")
        self.unrelated.write_text("other = 1\n")
        self.git("commit", "-am", "One")
        self.git("switch", "-c", "two", "HEAD^")
        self.unrelated.write_text("other = 2\n")
        self.git("commit", "-am", "Two")
        self.git("merge", "one", fail=True)
        index = self.git("ls-files", "-u")
        content = self.unrelated.read_bytes()
        self.assertTrue(index)
        output = self.call(
            "uv", "run", "--locked", "python", "tools/check_staged.py", fail=True
        )
        self.assertIn("Resolve merge conflicts", output)
        self.assertEqual(self.git("ls-files", "-u"), index)
        self.assertEqual(self.unrelated.read_bytes(), content)

    def test_preserve_shared_hook_from_linked_worktree(self):
        linked = self.repo.parent / "linked"
        self.git("worktree", "add", "--detach", str(linked))
        original = b"#!/bin/sh\nexit 0\n"
        self.hook.write_bytes(original)
        self.hook.chmod(0o755)
        for action in ("install", "uninstall"):
            self.manage(action, cwd=linked, fail=True)
            self.assertEqual(self.hook.read_bytes(), original)
            self.assertTrue(os.access(self.hook, os.X_OK))
            self.assertEqual(self.git("status", "--porcelain", cwd=linked), "")

    def test_preserve_custom_hook_directory(self):
        self.git("config", "core.hooksPath", "custom")
        custom = self.repo / "custom"
        custom.mkdir()
        for action in ("install", "uninstall"):
            self.manage(action, fail=True)
            self.assertEqual(
                self.git("config", "--get", "core.hooksPath").strip(), "custom"
            )
            self.assertFalse(self.hook.exists())
            self.assertEqual(list(custom.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
