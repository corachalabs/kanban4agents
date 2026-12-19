"""Compare card policies on one temporary board, using only the public CLI."""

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

    def call(*args, rejected=False):
        result = subprocess.run(
            [sys.executable, "-B", CLI, "--root", root, *args],
            text=True,
            capture_output=True,
            timeout=10,
        )
        if result.returncode != (1 if rejected else 0):
            raise RuntimeError(result.stderr or result.stdout)
        return json.loads(result.stderr if rejected else result.stdout)

    def apply(*args):
        token = call(*args)["token"]
        return call(*args, "--apply", token)["card"]

    actor = ("--actor", "human:riley")
    for kind, title, criterion in [
        (None, "Add date filters", "Only matches in range appear"),
        ("hotfix", "Fix empty queries", "Empty input returns no results"),
        ("documentation", "Explain filters", "Examples cover both endpoints"),
        ("runbook", "Document rollback", "Operators can restore the old index"),
        ("research", "Compare indexes", "Report names the faster index"),
    ]:
        route = ("--type", kind) if kind else ()
        card = apply(
            "create", title, *route, "--accept", criterion, "--next", title, *actor
        )
        print(f"#{card['id']}  {card['type'] or '(default)'} -> {card['profile']}")
        print("  Stages  " + " / ".join(card["stages"]))
        print("  Gates   " + ", ".join(card["required"]))

    study = next(c for c in call("board")["cards"] if c["type"] == "research")
    number = str(study["id"])
    apply("claim", number, *actor)
    for stage in study["stages"][1:]:
        apply("move", number, stage, *actor)
    apply("prove", number, "A1", "Fixture 9 ranks index B first", *actor)
    refusal = call("deliver", number, *actor, rejected=True)
    print("\nResearch delivery refused. " + refusal["error"])
    apply("prove", number, "gate:report", "Sample report 9, table 2", *actor)
    apply("prove", number, "gate:sources", "Sample data sets 9A and 9B", *actor)
    print("Research outcome  " + apply("deliver", number, *actor)["outcome"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as project:
        demo(Path(project))
