"""Check staged blobs without editing the worktree, the index or the stash."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile


def git(*args):
    return subprocess.check_output(["git", *args])


def staged_python():
    if git("ls-files", "--unmerged", "-z"):
        sys.exit("Resolve merge conflicts before checking staged Python files.")
    # No rename detection means exactly one path per raw record. Take the
    # destination blob, including for files with additional unstaged edits.
    records = git(
        "diff",
        "--cached",
        "--raw",
        "-z",
        "--no-abbrev",
        "--no-renames",
        "--diff-filter=AMT",
    ).split(b"\0")
    for metadata, name in zip(records[::2], records[1::2]):
        _, mode, _, blob, _ = metadata.split()
        if mode in (b"100644", b"100755") and name.endswith((b".py", b".pyi")):
            yield Path(os.fsdecode(name)), blob.decode("ascii")


def main():
    with tempfile.TemporaryDirectory(prefix="k4a-staged-") as directory:
        files = []
        for path, blob in staged_python():
            if path.is_absolute() or ".." in path.parts:
                sys.exit("Invalid path in Git index")
            copy = Path(directory) / path
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(git("cat-file", "blob", blob))
            files.append(copy)
        if not files:
            return 0
        result = subprocess.run(
            [
                "uv",
                "run",
                "--locked",
                "black",
                "--check",
                "--diff",
                "--config",
                "pyproject.toml",
                "--",
                *files,
            ]
        )
        if result.returncode:
            print(
                "Run uv run --locked black on the affected files and review what you stage.",
                file=sys.stderr,
            )
        return result.returncode


if __name__ == "__main__":
    sys.exit(main())
