"""Pure transitions over one board. No I/O, implicit assignments or dispatch."""

from copy import deepcopy
import re

from . import checks, classification
from .profiles import alias_for, text


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"(human|ai|bot):[A-Za-z0-9][A-Za-z0-9._-]{0,79}", value
    ):
        raise ValueError(
            "Use a stable identity such as human:alex, ai:builder or bot:ci"
        )
    return value


def lookup(cards, number):
    if number not in cards:
        raise ValueError(f"No card #{number}")
    return cards[number]


def outstanding(card, cards):
    return [n for n in card["depends_on"] if lookup(cards, n)["outcome"] != "Delivered"]


def _required(card):
    keys = [f"A{i}" for i in range(1, len(card["acceptance"]) + 1)]
    keys.extend("gate:" + gate for gate in card["required"])
    return keys


def _missing(card, verdicts):
    satisfied = card["evidence"].keys() - verdicts.keys()
    satisfied.update(key for key, status in verdicts.items() if status == "passing")
    return [key for key in _required(card) if key not in satisfied]


def missing(card: dict) -> list[str]:
    """Require a passing report for every revision gate, even with text evidence."""
    return _missing(card, checks.verdicts(card))


def view(card, cards):
    verdicts = checks.verdicts(card)
    result = dict(
        card, waiting_for=outstanding(card, cards), missing=_missing(card, verdicts)
    )
    if verdicts:
        result["checks"] = verdicts
    return result


def ordered(cards, config):
    def rank(card):
        return config["priorities"].index(card["priority"]), card["id"]

    return sorted(cards.values(), key=rank)


def validate_dependencies(number, dependencies, cards):
    todo = list(dependencies)
    seen = set()
    while todo:
        n = todo.pop()
        if n == number:
            raise ValueError("A dependency would create a cycle")
        if n not in seen:
            seen.add(n)
            todo.extend(lookup(cards, n)["depends_on"])
    return sorted(set(dependencies))


def new_card(cards, config, change):
    title = text(change["title"], "Title")
    acceptance = [text(item, "Acceptance") for item in change["accept"]]
    if not acceptance or len(set(acceptance)) != len(acceptance):
        raise ValueError("Give each criterion once")
    policy = classification.decide(config, change, title, acceptance)
    issue = change.get("issue")
    if issue is not None and (issue < 1 or config["provider"] == "local"):
        raise ValueError(
            "A linked issue needs a positive number and a configured provider"
        )
    for item in cards.values():
        if issue is not None and issue == item["issue"]:
            raise ValueError(f"Issue already linked to card #{item['id']}")
        if not item["outcome"] and title.casefold() == item["title"].casefold():
            raise ValueError(f"Open card #{item['id']} already has that title")
    number = max(cards, default=0) + 1
    return {
        "id": number,
        "title": title,
        "issue": issue,
        "acceptance": acceptance,
        "priority": change.get("priority", config["priorities"][-1]),
        "depends_on": validate_dependencies(
            number, change.get("depends_on", []), cards
        ),
        **policy,
        "stage": policy["stages"][0],
        "outcome": None,
        "owner": None,
        "owners": [],
        "next": text(change["next"], "Next action"),
        "blocker": None,
        "evidence": {},
    }


def _invalidate_evidence(card):
    card["evidence"].clear()
    card.pop("reports", None)


def _invalidate_review(card):
    for gate in card["required"]:
        if alias_for(gate) == "review":
            card["evidence"].pop("gate:" + gate, None)


def _prove(card, change):
    key = change["key"]
    if key not in _required(card):
        raise ValueError(f"Unknown evidence key {key}")
    if key in checks.keys(card):
        raise ValueError(f"Use check for revision evidence on {key}")
    card["evidence"][key] = {
        "actor": change["actor"],
        "proof": text(change["proof"], "Proof"),
    }
    # Release receipts may arrive after review without invalidating the decision.
    if key.startswith("A"):
        _invalidate_review(card)


def transition(cards, config, change):  # ruff: ignore[C901, PLR0912, PLR0915] Existing complexity tracked in #62
    actor = identity(change["actor"])
    op = change["op"]
    if "priority" in change and change["priority"] not in config["priorities"]:
        raise ValueError(f"Choose a priority from {config['priorities']}")
    if op == "create":
        return new_card(cards, config, change)

    if "type" in change:
        raise ValueError("A card type is fixed at creation")
    if change.keys() & {
        "suggest",
        "ambiguous",
        "override_type",
        "override_reason",
        "classification",
    }:
        raise ValueError("Classification is fixed at creation")
    card = deepcopy(lookup(cards, change["id"]))
    stages = card["stages"]
    if card["outcome"]:
        raise ValueError("Delivered cards are immutable")
    owner = card["owner"]
    review = op == "prove" and alias_for(change["key"]) == "gate:review"
    if review:
        if not owner or actor in card["owners"]:
            raise ValueError("Review needs a claimed card and an independent reviewer")
    elif owner and actor != owner:
        raise ValueError(f"Card belongs to {owner}. Request a handoff")
    elif not owner and op not in ("claim", "plan", "block", "unblock"):
        raise ValueError("Claim the card first")

    waiting = outstanding(card, cards)
    if op in ("claim", "move", "prove", "target", "check", "deliver") and (
        waiting or card["blocker"]
    ):
        raise ValueError(
            f"Blocked. Check the blocker and pending dependencies {waiting}"
        )

    if "next" in change:
        card["next"] = text(change["next"], "Next action")
    if op in ("claim", "handoff"):
        if op == "claim" and owner:
            raise ValueError("Already claimed")
        target = actor if op == "claim" else identity(change["to"])
        if target == owner:
            raise ValueError("Handoff requires a different owner")
        card["owner"] = target
        if target not in card["owners"]:
            card["owners"].append(target)
        # A reviewer taking over execution can no longer be independent.
        card["evidence"] = {
            k: v
            for k, v in card["evidence"].items()
            if not (alias_for(k) == "gate:review" and v["actor"] == target)
        }
    elif op == "plan":
        if not any(k in change for k in ("next", "priority", "depends_on")):
            raise ValueError("Specify a next action, priority or dependency list")
        if "priority" in change:
            card["priority"] = change["priority"]
        if "depends_on" in change:
            deps = validate_dependencies(card["id"], change["depends_on"], cards)
            if deps != card["depends_on"]:
                card["depends_on"] = deps
                _invalidate_evidence(card)
    elif op == "block":
        card["blocker"] = {
            "reason": text(change["reason"], "Reason"),
            "until": text(change["until"], "Unblock condition"),
        }
    elif op == "unblock":
        if not card["blocker"]:
            raise ValueError("No explicit blocker to clear")
        text(change["reason"], "Resolution")
        card["blocker"] = None
    elif op == "move":
        target = change["stage"]
        current = stages.index(card["stage"])
        if target not in stages:
            raise ValueError(
                f"Unknown stage. Choose from {stages}. Use deliver for closure"
            )
        if stages.index(target) > current + 1:
            raise ValueError(f"Next stage is {stages[current + 1]}")
        if stages.index(target) < current:
            _invalidate_evidence(card)
        card["stage"] = target
    elif op == "prove":
        _prove(card, change)
    elif op in ("target", "check"):
        checks.record(card, change)
        if op == "target" and card["target"] != cards[card["id"]].get("target"):
            _invalidate_review(card)
    elif op == "deliver":
        if card["stage"] != stages[-1]:
            raise ValueError(f"Reach {stages[-1]} before delivery")
        remaining = missing(card)
        if remaining:
            raise ValueError(f"Missing evidence for {remaining}")
        card.update(outcome="Delivered", stage=None, next=None)
    else:
        raise ValueError("Unknown board operation")
    if card == cards[card["id"]]:
        raise ValueError("No state change")
    return card
