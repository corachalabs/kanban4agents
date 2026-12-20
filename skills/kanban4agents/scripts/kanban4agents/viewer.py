"""Read-only views shared by plain output and the optional terminal app."""

import sys

from . import board


def literal(value):
    """Keep control codes, line breaks and directional overrides out of the terminal."""
    return "".join(c if c.isprintable() else " " for c in str(value))


def references(numbers):
    return ", ".join(f"#{n}" for n in numbers) or "None"


def stage(card):
    return card["outcome"] or card["stage"]


def impediments(card):
    reasons = []
    if card["blocker"]:
        reasons.append("Blocked: " + card["blocker"]["reason"])
    if card["waiting_for"]:
        reasons.append("Waiting for " + references(card["waiting_for"]))
    return " · ".join(reasons)


def summary(card):
    owner = card["owner"] or "Unassigned"
    return literal(
        f"#{card['id']}  {card['priority']}  {stage(card)}  {owner}  {card['title']}"
    )


def details(result):
    """Labelled sections, preserving the saved workflow and event order."""
    card = result["card"]
    yield "Local card", [summary(card)]
    if card["issue"]:
        yield "Linked issue", [f"#{card['issue']}"]
    yield "Workflow", [f"{card['profile']} · " + " → ".join(card["stages"])]
    yield "Next action", [card["next"] or "Delivered"]
    yield "Dependencies", [references(card["depends_on"])]
    if card["blocker"]:
        yield "Blocker", [
            card["blocker"]["reason"],
            "Resume when: " + card["blocker"]["until"],
        ]
    if card["waiting_for"]:
        yield "Waiting for", [references(card["waiting_for"])]
    yield "Acceptance criteria", [
        f"A{i}  {value}" for i, value in enumerate(card["acceptance"], 1)
    ]
    yield "Missing checks", [", ".join(card["missing"]) or "None"]
    yield "Evidence", [
        f"{key}  {entry['proof']}  ({entry['actor']})"
        for key, entry in card["evidence"].items()
    ] or ["None"]
    events = []
    for event in result["history"]:
        request = event["request"]
        changes = " · ".join(
            f"{k}={v}" for k, v in request.items() if k not in ("op", "actor", "id")
        )
        events.append(
            f"{event['recorded']}  {request['actor']}  {request['op']}  {changes}".rstrip()
        )
    yield "History", events


def snapshot(result):
    if "card" in result:
        for label, lines in details(result):
            print(label)
            for line in lines:
                print("  " + literal(line))
    else:
        print(literal(result["project"]["name"]))
        if not result["cards"]:
            print("No matching cards")
        for card in result["cards"]:
            print(summary(card))
            if reason := impediments(card):
                print("  " + literal(reason))


def read(root, number, include_all):
    request = (
        {"op": "show", "id": number}
        if number is not None
        else {"op": "board", "all": include_all}
    )
    return board.run(root, request)


def view(root, number=None, include_all=False):
    result = read(root, number, include_all)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        snapshot(result)
        return 0

    try:
        from .tui import Viewer
    except ModuleNotFoundError as error:
        if error.name not in {"textual", "rich"}:
            raise
        print(
            "Interactive view requires the optional kanban4agents[tui] extra. "
            "For the standalone script, install 'textual>=6' in its Python environment.",
            file=sys.stderr,
        )
        return 1
    app = Viewer(root, result, include_all)
    app.run()
    return app.return_code or 0
