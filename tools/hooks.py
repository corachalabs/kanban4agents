"""Install or remove only this project's opt-in pre-commit hook."""

import argparse
from pathlib import Path
import subprocess

# Git shares its hook directory across worktrees. Older branches can lack
# this check. Do not have Lefthook regenerate hooks or stash local edits.
HOOK = b"""#!/bin/sh
# Kanban4Agents pre-commit
test -f tools/check_staged.py || exit 0
exec uv run --locked lefthook run pre-commit --no-auto-install --no-stage-fixed
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "uninstall"))
    action = parser.parse_args().action
    configured = subprocess.run(
        ["git", "config", "--get", "core.hooksPath"], stdout=subprocess.DEVNULL
    )
    if configured.returncode != 1:
        parser.error("Cannot manage hooks with a custom or unreadable core.hooksPath")

    path = subprocess.check_output(
        ["git", "rev-parse", "--git-path", "hooks/pre-commit"], text=True
    )
    hook = Path(path.rstrip("\n"))
    if hook.is_symlink() or hook.parent.is_symlink():
        parser.error("Refusing to follow a symlink in the hook path")
    if hook.exists():
        if not hook.is_file() or hook.read_bytes() != HOOK:
            parser.error(f"Existing hook left intact at {hook}")
        if action == "uninstall":
            hook.unlink()
            print(f"Removed {hook}")
        elif not hook.stat().st_mode & 0o100:
            hook.chmod(hook.stat().st_mode | 0o100)
    elif action == "install":
        hook.parent.mkdir(parents=True, exist_ok=True)
        with hook.open("xb") as stream:
            stream.write(HOOK)
        hook.chmod(0o755)
        print(f"Installed {hook}")


if __name__ == "__main__":
    main()
