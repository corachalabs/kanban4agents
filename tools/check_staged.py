"""Check staged blobs without editing the worktree, the index or the stash."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

CONFIG = {"pyproject.toml", ".jscpd.json", ".jscpd-baseline.json"}


def _git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], timeout=30)


def _staged_paths() -> set[str]:
    if _git("ls-files", "--unmerged", "-z"):
        sys.exit("Resolve merge conflicts before checking staged Python files.")
    names = _git("diff", "--cached", "--name-only", "--no-renames", "-z")
    return {
        os.fsdecode(name)
        for name in names.split(b"\0")
        if name.endswith((b".py", b".pyi")) or os.fsdecode(name) in CONFIG
    }


def _snapshot_index(directory: Path, staged: set[str]) -> list[str]:
    """Include unchanged Python for cross-file clones. Return Ruff's staged paths."""
    changed = []
    for record in _git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        metadata, raw_name = record.split(b"\t", 1)
        mode, blob, _ = metadata.split()
        name = os.fsdecode(raw_name)
        if mode not in (b"100644", b"100755"):
            continue
        if name not in CONFIG and not name.endswith((".py", ".pyi")):
            continue
        path = Path(name)
        if path.is_absolute() or ".." in path.parts:
            sys.exit("Invalid path in Git index")
        copy = directory / path
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(_git("cat-file", "blob", blob.decode("ascii")))
        if name in staged and name not in CONFIG:
            changed.append(name)
    for name in CONFIG:
        if not (directory / name).is_file():
            sys.exit(f"Missing regular file in Git index: {name}")
    return changed


def main() -> int:
    """Run the locked development tools from the hook's uv environment."""
    staged = _staged_paths()
    if not staged:
        return 0
    with tempfile.TemporaryDirectory(prefix="k4a-staged-") as directory:
        files = _snapshot_index(Path(directory), staged)
        if files:
            for args in (("format", "--check", "--diff"), ("check", "--no-fix")):
                result = subprocess.run(
                    ["ruff", *args, "--config", "pyproject.toml", "--", *files],
                    cwd=directory,
                    timeout=60,
                )
                if result.returncode:
                    print(
                        f"Run uv run --locked ruff {args[0]} on the affected files "
                        "and review what you stage.",
                        file=sys.stderr,
                    )
                    return result.returncode
        return subprocess.run(
            [
                "jscpd",
                "--baseline",
                ".jscpd-baseline.json",
                "--fail-on-new-clones",
                "--new-only",
                ".",
            ],
            cwd=directory,
            timeout=60,
        ).returncode


if __name__ == "__main__":
    sys.exit(main())
