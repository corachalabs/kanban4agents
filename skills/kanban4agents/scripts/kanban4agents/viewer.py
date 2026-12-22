"""Read-only views shared by plain output and the optional terminal app."""

import sys
from collections.abc import Iterable, Iterator
from importlib.util import find_spec
from pathlib import Path
from typing import NotRequired, TypedDict

from . import board


class Card(TypedDict):
    """Fields used by the viewer from a board or show response."""

    id: int
    title: str
    issue: int | None
    priority: str
    owner: str | None
    stage: str | None
    outcome: str | None
    profile: str
    stages: list[str]
    next: str | None
    depends_on: list[int]
    blocker: dict[str, str] | None
    waiting_for: list[int]
    acceptance: list[str]
    missing: list[str]
    evidence: dict[str, dict[str, str]]
    target: NotRequired[dict[str, str]]
    checks: NotRequired[dict[str, str]]


class _Project(TypedDict):
    name: str
    stages: list[str]


class _Event(TypedDict):
    recorded: str
    request: dict[str, object]


class BoardView(TypedDict):
    project: _Project
    cards: list[Card]


class CardView(TypedDict):
    card: Card
    history: list[_Event]


def literal(value: object) -> str:
    """Keep control codes, line breaks and directional overrides out of the terminal."""
    return "".join(char if char.isprintable() else " " for char in str(value))


def _references(numbers: Iterable[int]) -> str:
    return ", ".join(f"#{number}" for number in numbers) or "None"


def stage(card: Card) -> str:
    """Use the final outcome once a card has left its workflow."""
    label = card["outcome"] or card["stage"]
    if label is None:
        raise ValueError(f"Card #{card['id']} has no stage or outcome")
    return label


def owner_label(card: Card) -> str:
    """Show the same owner in every layout."""
    return card["owner"] or "Unassigned"


def impediments(card: Card) -> str:
    """Combine the explicit blocker and any outstanding dependencies."""
    reasons = []
    if blocker := card["blocker"]:
        reasons.append("Blocked: " + blocker["reason"])
    if card["waiting_for"]:
        reasons.append("Waiting for " + _references(card["waiting_for"]))
    return " · ".join(reasons)


def _summary(card: Card) -> str:
    return literal(
        f"#{card['id']}  {card['priority']}  {stage(card)}  "
        f"{owner_label(card)}  {card['title']}"
    )


def _history_entry(event: _Event) -> str:
    request = event["request"]
    changes = " · ".join(
        f"{key}={value}"
        for key, value in request.items()
        if key not in ("op", "actor", "id")
    )
    heading = f"{event['recorded']}  {request['actor']}  {request['op']}"
    return f"{heading}  {changes}".rstrip()


def details(result: CardView) -> Iterator[tuple[str, list[str]]]:
    """Yield labelled sections in the saved workflow and event order."""
    card = result["card"]
    yield "Local card", [_summary(card)]
    if card["issue"]:
        yield "Linked issue", [f"#{card['issue']}"]
    yield "Workflow", [f"{card['profile']} · " + " → ".join(card["stages"])]
    yield "Next action", [card["next"] or "Delivered"]
    yield "Dependencies", [_references(card["depends_on"])]
    if blocker := card["blocker"]:
        yield "Blocker", [blocker["reason"], "Resume when: " + blocker["until"]]
    if card["waiting_for"]:
        yield "Waiting for", [_references(card["waiting_for"])]
    yield (
        "Acceptance criteria",
        [f"A{index}  {value}" for index, value in enumerate(card["acceptance"], 1)],
    )
    if checks := card.get("checks"):
        target = card.get("target")
        yield (
            "Target",
            [f"{target['source']} @ {target['revision']}" if target else "Unknown"],
        )
        yield "Revision checks", [f"{k}  {v}" for k, v in checks.items()]
    yield "Missing checks", [", ".join(card["missing"]) or "None"]
    yield (
        "Evidence",
        [
            f"{key}  {entry['proof']}  ({entry['actor']})"
            for key, entry in card["evidence"].items()
        ]
        or ["None"],
    )
    yield "History", [_history_entry(event) for event in result["history"]]


def _snapshot(result: BoardView | CardView) -> None:
    if "card" in result:
        for label, lines in details(result):
            print(label)
            for line in lines:
                print("  " + literal(line))
        return

    print(literal(result["project"]["name"]))
    if not result["cards"]:
        print("No matching cards")
    for card in result["cards"]:
        print(_summary(card))
        if reason := impediments(card):
            print("  " + literal(reason))


def read(root: Path, number: int | None, *, include_all: bool) -> BoardView | CardView:
    """Read one card or a board without proposing or applying any changes."""
    request = (
        {"op": "show", "id": number}
        if number is not None
        else {"op": "board", "all": include_all}
    )
    return board.run(root, request)


def view(root: Path, number: int | None = None, *, include_all: bool = False) -> int:
    """Print a snapshot when redirected, or open the optional interactive viewer."""
    result = read(root, number, include_all=include_all)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        _snapshot(result)
        return 0

    if find_spec("textual") is None:
        print(
            "Interactive view requires the optional kanban4agents[tui] extra. "
            "For the standalone script, install 'textual>=6' in its Python environment.",
            file=sys.stderr,
        )
        return 1

    # Load optional dependencies only for an interactive terminal.
    from .tui import Viewer

    app = Viewer(root, result, include_all=include_all)
    app.run()
    return app.return_code or 0
