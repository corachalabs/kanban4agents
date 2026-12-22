"""Reported check results for an explicit source and revision. No execution or I/O."""

import re
from datetime import datetime
from urllib.parse import urlsplit


RESULTS = ("passed", "failed", "ran", "unknown")
_TARGET_FIELDS = {"op", "id", "actor", "source", "revision"}
_CHECK_FIELDS = _TARGET_FIELDS | {"key", "command", "at", "result", "link"}


def _matches(pattern: str, value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(pattern, value, re.ASCII))


def _validate_link(link):
    if not isinstance(link, str) or not link.isprintable():
        raise ValueError("Expected a run or artifact link")
    try:
        parsed = urlsplit(link)
        _ = parsed.port  # urlsplit validates the port on access.
    except ValueError:
        raise ValueError("Invalid run or artifact link") from None
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or any(c in link for c in " ?#\\")
    ):
        raise ValueError("Use an HTTPS link without credentials, query or fragment")


def _timestamp(report: dict) -> datetime:
    return datetime.fromisoformat(report["at"])


def _validate_report(change, required):
    if change.keys() - _CHECK_FIELDS or change.get("key") not in required:
        raise ValueError("Choose a revision check on this card")
    # Reject argument strings before they can enter a preview or an event.
    if not _matches(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", change.get("command")):
        raise ValueError("Supply only the executable name without arguments")
    if change.get("result") not in RESULTS:
        raise ValueError(f"Choose a reported result from {RESULTS}")
    at = change.get("at")
    if not _matches(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)", at):
        raise ValueError("Supply a UTC timestamp such as 2026-01-02T03:04:05Z")
    _timestamp(change)
    if "link" in change:
        _validate_link(change["link"])


def _identity(record: dict) -> tuple[str, str, str]:
    return record["source"], record["key"], record["revision"]


def _save_report(card, change):
    reports = card.setdefault("reports", [])
    identity = _identity(change)
    previous = next((r for r in reports if _identity(r) == identity), None)
    if previous:
        if _timestamp(change) <= _timestamp(previous):
            raise ValueError("A rerun needs a later UTC timestamp")
        reports.remove(previous)
    reports.append({k: v for k, v in change.items() if k not in ("op", "id")})
    # An unknown revision wins a tie with an exact one, regardless of arrival order.
    reports.sort(key=lambda r: (_timestamp(r), r["revision"].lower() == "unknown"))


def keys(card: dict) -> list[str]:
    """Return exact gate keys from the card's saved revision policy."""
    return ["gate:" + gate for gate in card.get("revision_checks", [])]


def record(card: dict, change: dict) -> None:
    """Keep the latest report per identity. Earlier attempts stay in the event log."""
    required = keys(card)
    if not required:
        raise ValueError("This card has no revision checks")
    source, revision = change.get("source"), change.get("revision")
    if (
        not _matches(r"[A-Za-z0-9][\w.-]*(?:/[A-Za-z0-9][\w.-]*)*", source)
        or source.lower() == "unknown"
    ):
        raise ValueError("Supply a stable source such as code.example/team/project")
    if not _matches(r"[A-Za-z0-9][\w.:-]*", revision) or revision.lower() == "head":
        raise ValueError("Supply an exact revision or unknown")
    if change["op"] == "target":
        if change.keys() - _TARGET_FIELDS:
            raise ValueError("Unexpected target fields")
        card["target"] = {"source": source, "revision": revision}
        return
    _validate_report(change, required)
    _save_report(card, change)


def verdicts(card: dict) -> dict[str, str]:
    """Compare the saved requirements with shared reports, never a local HEAD."""
    target = card.get("target")
    if not target or target["revision"].lower() == "unknown":
        return dict.fromkeys(keys(card), "unknown")
    statuses = dict.fromkeys(keys(card), "missing")
    for report in card.get("reports", []):
        key = report["key"]
        if statuses[key] == "missing":
            statuses[key] = "stale"
        if report["source"] != target["source"]:
            continue
        if report["revision"].lower() == "unknown":
            statuses[key] = "unknown"
        elif report["revision"] == target["revision"]:
            statuses[key] = {"passed": "passing", "failed": "failed"}.get(
                report["result"], "unknown"
            )
    return statuses
