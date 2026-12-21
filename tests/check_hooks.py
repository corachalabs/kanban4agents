"""Exercise the opt-in Git hook in disposable repositories with the uv cache."""

import os

import pytest
from git_fixture import GitFixture


class HookCheck(GitFixture):
    def setUp(self):
        super().setUp()
        self.env["UV_OFFLINE"] = "1"

    def manage(self, action, **kwargs):
        return self.call(
            "uv", "run", "--locked", "python", "tools/hooks.py", action, **kwargs
        )

    def test_managed_hook_uses_the_linked_index(self):
        linked = self.repo.parent / "linked"
        self.git("worktree", "add", "--detach", str(linked))
        self.manage("install")
        (linked / "other.py").write_text("other=1\n")
        self.git("add", "other.py", cwd=linked)
        output = self.git("commit", "-m", "Unformatted", cwd=linked, fail=True)
        self.assertIn("ruff format", output)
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


@pytest.fixture
def checkout(request: pytest.FixtureRequest) -> HookCheck:
    """Reuse the disposable Git repository and its offline uv environment."""
    repo = HookCheck()
    request.addfinalizer(repo.doCleanups)
    repo.setUp()
    repo.manage("install")
    return repo


@pytest.mark.parametrize(
    ("name", "bad_content", "diagnostic"),
    [
        ("-with spaces.py", "value=1\n", "ruff format"),
        ("sample.pyi", "value=1\n", "ruff format"),
        ("undefined.py", "value = unknown_variable\n", "F821"),
    ],
)
def test_only_staged_bytes_reach_ruff_and_the_commit(
    checkout: HookCheck, name: str, bad_content: str, diagnostic: str
) -> None:
    checkout.hook.chmod(0o644)
    checkout.manage("install")
    assert os.access(checkout.hook, os.X_OK)
    checkout.unrelated.write_text("other=1\n")
    source = checkout.repo / name
    source.write_text(bad_content)
    checkout.git("add", "--", name)
    source.write_text("value = 2\n")
    before = checkout.git("write-tree")
    output = checkout.git("commit", "-m", "Bad index", fail=True)
    assert diagnostic in output
    assert checkout.git("write-tree") == before
    assert source.read_text() == "value = 2\n"

    checkout.git("add", "--", name)
    source.write_text("value=3\n")
    checkout.git("commit", "-m", "Good index")
    assert checkout.git("show", f"HEAD:{name}") == "value = 2\n"
    assert source.read_text() == "value=3\n"
    assert checkout.git("show", "HEAD:other.py") == "other = 0\n"
    assert checkout.unrelated.read_text() == "other=1\n"
    checkout.manage("uninstall")
    assert not checkout.hook.exists()


def test_staged_copy_matches_unchanged_file_in_index(checkout: HookCheck) -> None:
    original = checkout.repo / "original.py"
    content = "".join(f"section_{i} = ({i}, {i + 1})\n" for i in range(12))
    original.write_text(content)
    checkout.git("add", original.name)
    checkout.git("commit", "-m", "Original")

    copy = checkout.repo / "copy.py"
    copy.write_text(content)
    checkout.git("add", copy.name)
    before = checkout.git("write-tree")
    # Neither the source nor the duplicate is present in the working files.
    original.write_text("other = 0\n")
    copy.write_text("other = 1\n")
    (checkout.repo / ".jscpd.json").write_text('{"minTokens": 99999}\n')
    output = checkout.git("commit", "-m", "Duplicate", fail=True)
    assert original.name in output and copy.name in output
    assert checkout.git("write-tree") == before
    assert original.read_text() == "other = 0\n"
    assert copy.read_text() == "other = 1\n"
