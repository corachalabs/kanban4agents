"""Exercise the opt-in Git hook in disposable repositories with the uv cache."""

import os
import unittest

from git_fixture import GitFixture


class HookCheck(GitFixture):
    def setUp(self):
        super().setUp()
        self.env["UV_OFFLINE"] = "1"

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
