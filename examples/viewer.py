"""Browse a temporary search project with synthetic cards and evidence."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "skills/kanban4agents/scripts/kanban.py"


def demo(root):
    shutil.copyfile(HERE / "card-types.toml", root / ".kanban4agents.toml")
    command = [sys.executable, "-B", CLI, "--root", root]

    def apply(*args, actor="human:riley"):
        # Only the synthetic changes in this temporary project are authorized.
        request = [*command, *args, "--actor", actor]
        preview = json.loads(subprocess.check_output(request, timeout=10))
        subprocess.check_output([*request, "--apply", preview["token"]], timeout=10)

    def create(kind, priority, title, criterion, action, *options):
        apply(
            "create",
            title,
            "--type",
            kind,
            "--priority",
            priority,
            "--accept",
            criterion,
            "--next",
            action,
            *options,
        )

    create(
        "hotfix",
        "P1",
        "Fix empty queries",
        "Whitespace returns no results",
        "Replay the failing query",
    )
    apply("claim", "1", actor="ai:ember")
    apply("move", "1", "Doing", actor="ai:ember")
    apply(
        "block",
        "1",
        "--reason",
        "Missing query sample",
        "--until",
        "A sanitized sample is available",
        actor="ai:ember",
    )
    create(
        "documentation",
        "P0",
        "Publish search examples",
        "Examples cover blank and nonempty queries",
        "Verify examples against the fix",
        "--depends-on",
        "1",
    )
    create(
        "runbook",
        "P2",
        "Document index rollback",
        "Operators can restore the previous index",
        "Request an independent review",
    )
    apply("claim", "3")
    apply("move", "3", "Draft")
    apply("prove", "3", "A1", "Demo restore recovered all 500 records")
    create(
        "research",
        "P3",
        "Compare two indexes",
        "The report names the faster index",
        "Run the benchmark",
    )
    apply("claim", "4")
    apply("move", "4", "Ready")
    apply("move", "4", "Doing")
    apply("prove", "4", "A1", "Index B was faster in all three sample runs")
    apply("prove", "4", "gate:report", "Demo report, table 2")
    apply("prove", "4", "gate:sources", "Sample query sets A and B")
    apply("deliver", "4")
    return subprocess.call([*command, "view", "--all"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as project:
        raise SystemExit(demo(Path(project)))
