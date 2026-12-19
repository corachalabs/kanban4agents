"""Compare simulated agent decisions and human approval on temporary boards."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "skills/kanban4agents/scripts/kanban.py"


def example(root, mode, ambiguous=False):
    source = (HERE / "classification.toml").read_text(encoding="utf-8")
    config = source.replace('mode = "automatic"', f'mode = "{mode}"')
    (root / ".kanban4agents.toml").write_text(config, encoding="utf-8")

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

    if ambiguous:
        title = "Resolve a mismatch between the guide and the service"
        reason = (
            "The report does not say whether the guide or the live service is wrong."
        )
        choice = ("--ambiguous",)
    else:
        title = "Correct the guide's date format example"
        reason = "Only the example needs an edit. The service already uses ISO dates."
        choice = ("--type" if mode == "explicit" else "--suggest", "docs")
    request = (
        "create",
        title,
        "--actor",
        "ai:ember",
        *choice,
        "--reason",
        reason,
        "--accept",
        "The guide and service agree on ISO dates",
        "--next",
        "Compare the guide example with the API response",
    )
    preview = call(*request)
    apply = (*request, "--apply", preview["token"])
    if preview["confirmation_required"] != (mode == "assisted"):
        raise RuntimeError("Unexpected confirmation policy")
    if mode == "assisted":
        refusal = call(*apply, rejected=True)
        print("Assisted creation refused. " + refusal["error"])
        apply += ("--confirmed-by", "human:pat")

    saved = call(*apply)["card"]
    record = call("show", str(saved["id"]))
    card = record["card"]
    decision = card["classification"]
    if decision != record["history"][0]["classification"]:
        raise RuntimeError("The card and creation history disagree")
    route = "fallback" if decision["fallback_used"] else card["type"]
    print(f"{decision['mode']}  {decision['actor']}  {route} -> {card['profile']}")
    print("  " + decision["reason"])
    if decision["confirmed_by"]:
        print("  Confirmed by " + decision["confirmed_by"])


if __name__ == "__main__":
    print("All agent decisions and approvals are simulated.\n")
    for mode, ambiguous in [
        ("explicit", False),
        ("assisted", False),
        ("automatic", False),
        ("automatic", True),
    ]:
        with tempfile.TemporaryDirectory() as project:
            example(Path(project), mode, ambiguous)
