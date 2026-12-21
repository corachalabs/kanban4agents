#!/usr/bin/env python3
"""Run the CLI from a standalone copy of the skill."""

import sys

if __name__ == "__main__":
    if sys.version_info < (3, 15):
        sys.exit(
            "Kanban4Agents requires Python 3.15 or newer. "
            "Run this script with uv run --no-project --isolated --python 3.15 "
            "or a separate Python 3.15+ interpreter."
        )

    from kanban4agents.cli import main

    raise SystemExit(main())
