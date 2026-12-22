"""Run a synthetic two-card delivery, isolated in a temporary project."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

CLI = Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts/kanban.py"


def demo(project):
    def call(*args, rejected=False):
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "--root", project, *args],
            text=True,
            capture_output=True,
            timeout=10,
        )
        expected = 1 if rejected else 0
        if result.returncode != expected:
            raise RuntimeError(result.stderr or result.stdout)
        return json.loads(result.stderr if rejected else result.stdout)

    def simulate(*args):
        # Only the synthetic changes in this demo are pre-authorized.
        preview = call(*args)
        return call(*args, "--apply", preview["token"])

    def board():
        print(f"{'ID':<4} {'Priority':<10} {'Title':<20} {'State':<14} Owner")
        for card in call("board", "--all")["cards"]:
            state = card["outcome"] or card["stage"]
            if card["waiting_for"]:
                state = "Waiting on #" + str(card["waiting_for"][0])
            print(
                f"{card['id']:<4} {card['priority']:<10} {card['title']:<20} "
                f"{state:<14} {card['owner'] or '-'}"
            )
        print("Next available card #" + str(call("next")["card"]["id"]))

    lead = ("--actor", "human:riley")
    worker = ("--actor", "ai:ember")
    simulate(
        "init",
        "--name",
        "Sample project",
        "--backend",
        "sqlite",
        "--profile",
        "software",
    )
    simulate(
        "create",
        "Sort quantities",
        "--accept",
        "2 precedes 10",
        "--priority",
        "P1",
        "--next",
        "Test numerical order",
        *lead,
    )
    simulate(
        "create",
        "Publish example",
        "--accept",
        "Public page shows the sorted sample",
        "--next",
        "Verify the sample",
        "--priority",
        "P0",
        "--depends-on",
        "1",
        *lead,
    )
    board()
    simulate("claim", "1", *worker)
    for stage in ("Ready", "Doing", "Review", "Testing"):
        simulate("move", "1", stage, *worker)
    simulate("prove", "1", "A1", "Demo fixture 17 shows 2 before 10", *worker)
    simulate("prove", "1", "gate:tests", "Demo fixture 17 passed", *worker)
    rejection = call("deliver", "1", *worker, rejected=True)
    print("\nDelivery refused. " + rejection["error"])
    simulate(
        "prove", "1", "gate:review", "Simulated review 18 approved fixture 17", *lead
    )
    simulate("deliver", "1", *worker)
    print("Independent review recorded. Delivery accepted.\n")
    board()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        demo(root)
