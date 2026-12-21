"""Browse a temporary search project with synthetic cards and evidence."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "skills/kanban4agents/scripts/kanban.py"
SETUP_TIMEOUT_SECONDS = 10


def _apply(
    command: list[str], *args: str, actor: str = "human:riley", **options: str
) -> None:
    """Preview and apply only the synthetic changes in the temporary project."""
    request = [*command, *args, "--actor", actor]
    for name, value in options.items():
        request.extend(("--" + name.replace("_", "-"), value))
    preview = json.loads(
        subprocess.check_output(request, timeout=SETUP_TIMEOUT_SECONDS)
    )
    subprocess.check_output(
        [*request, "--apply", preview["token"]], timeout=SETUP_TIMEOUT_SECONDS
    )


def demo(root: Path) -> int:
    """Create sample cards and open the viewer until the user quits."""
    shutil.copyfile(HERE / "card-types.toml", root / ".kanban4agents.toml")
    command = [sys.executable, "-B", str(CLI), "--root", str(root)]

    _apply(
        command,
        "create",
        "Fix empty queries",
        type="hotfix",
        priority="P1",
        accept="Whitespace returns no results",
        next="Replay the failing query",
    )
    _apply(command, "claim", "1", actor="ai:ember")
    _apply(command, "move", "1", "Doing", actor="ai:ember")
    _apply(
        command,
        "block",
        "1",
        reason="Missing query sample",
        until="A sanitized sample is available",
        actor="ai:ember",
    )
    _apply(
        command,
        "create",
        "Publish search examples",
        type="documentation",
        priority="P0",
        accept="Examples cover blank and nonempty queries",
        next="Verify examples against the fix",
        depends_on="1",
    )
    _apply(
        command,
        "create",
        "Document index rollback",
        type="runbook",
        priority="P2",
        accept="Operators can restore the previous index",
        next="Request an independent review",
    )
    _apply(command, "claim", "3")
    _apply(command, "move", "3", "Draft")
    _apply(command, "prove", "3", "A1", "Demo restore recovered all 500 records")
    _apply(
        command,
        "create",
        "Compare two indexes",
        type="research",
        priority="P3",
        accept="The report names the faster index",
        next="Run the benchmark",
    )
    _apply(command, "claim", "4")
    _apply(command, "move", "4", "Ready")
    _apply(command, "move", "4", "Doing")
    _apply(command, "prove", "4", "A1", "Index B was faster in all three sample runs")
    _apply(command, "prove", "4", "gate:report", "Demo report, table 2")
    _apply(command, "prove", "4", "gate:sources", "Sample query sets A and B")
    _apply(command, "deliver", "4")
    return subprocess.call([*command, "view", "--all"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as project:
        raise SystemExit(demo(Path(project)))
