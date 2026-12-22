"""Replay one card's committed events in authority order, without reading a clock."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass(frozen=True)
class Event:
    """A recorded change with optional post-change state from the authority.

    Stage positions follow the card's saved workflow. Supply the full set of
    satisfied keys at creation and whenever evidence changes. A provider
    adapter must map native events to these semantics before replay.
    """

    kind: str
    recorded: str
    stage: int | None = None
    evidence: frozenset[str] | None = None


def committed(entry: dict, snapshot: dict, stages: list[str]) -> Event:
    """Project a local event without copying proof text or actor details."""
    stage = snapshot["stage"]
    return Event(
        entry["request"]["op"],
        entry["recorded"],
        stages.index(stage) if stage is not None else None,
        frozenset(snapshot["evidence"]),
    )


# Only actual card changes count. A read, reminder or session observation
# cannot become activity just because it has a timestamp.
_CHANGES = {
    "create",
    "claim",
    "plan",
    "handoff",
    "block",
    "unblock",
    "move",
    "prove",
    "deliver",
    "assigned",
    "unassigned",
    "metadata",
    "target",
    "check",
}


def _instant(value: str) -> datetime:
    try:
        instant = datetime.fromisoformat(value)
        if instant.utcoffset() is not None:
            return instant.astimezone(UTC)
    except TypeError, ValueError, OverflowError:
        pass
    raise ValueError("Expected an ISO 8601 timestamp with a UTC offset")


@dataclass
class _History:
    latest: datetime | None = None
    issues: set[str] = field(default_factory=set)
    stage: int | None = None
    evidence: frozenset[str] | None = None
    activity: str | None = None
    progress: str | None = None
    entered: str | None = None
    heartbeat: str | None = None

    def _stamp(self, recorded: str, observed: datetime) -> str | None:
        try:
            instant = _instant(recorded)
        except ValueError:
            self.issues.add("invalid_timestamp")
            return None
        if instant > observed:
            self.issues.add("future_timestamp")
            return None
        if self.latest is not None and instant < self.latest:
            self.issues.add("clock_skew")
            return None
        self.latest = instant
        return instant.isoformat()

    def _track_stage(self, event: Event, stamp: str | None) -> None:
        stage = event.stage
        if stage is None and event.kind not in ("move", "deliver"):
            return
        if stage == self.stage:
            return
        if event.kind == "create":
            self.entered = stamp
        elif event.kind == "move" and self.stage is not None and stage is not None:
            self.entered = stamp
            if stage > self.stage:
                self.progress = stamp
        else:
            # A snapshot can reveal a different stage without dating the move.
            self.entered = None
        self.stage = stage

    def apply(self, event: Event, observed: datetime) -> None:
        """A change with uncertain timing still affects the next comparison."""
        stamp = self._stamp(event.recorded, observed)
        if event.kind == "heartbeat":
            self.heartbeat = stamp
            return

        self.activity = stamp
        self._track_stage(event, stamp)
        if event.kind == "deliver" or (
            event.kind == "prove"
            and self.evidence is not None
            and event.evidence
            and event.evidence - self.evidence
        ):
            self.progress = stamp
        if event.kind == "prove" or event.evidence is not None:
            self.evidence = event.evidence


def replay(
    events: Iterable[Event],
    *,
    source: str,
    observed_at: str,
    coverage: str,
    evaluated_at: str,
) -> dict:
    """Report observed clocks and uncertainty, never substituting the read time."""
    if not source or coverage not in ("complete", "partial", "missing"):
        raise ValueError("Expected a source and complete, partial or missing coverage")
    observed = _instant(observed_at)
    evaluated = _instant(evaluated_at)
    if observed > evaluated:
        raise ValueError("Observation time is later than the evaluation time")

    history = _History()
    first = None
    for event in events:
        if coverage == "missing" or (
            event.kind not in _CHANGES and event.kind != "heartbeat"
        ):
            continue
        first = first or event.kind
        history.apply(event, observed)

    if first is None:
        coverage = "missing"
    elif first != "create":
        coverage = "partial"
    return {
        "source": source,
        "observed_at": observed.isoformat(),
        "evaluated_at": evaluated.isoformat(),
        "coverage": coverage,
        "issues": sorted(history.issues),
        "last_activity_at": history.activity,
        "last_progress_at": history.progress,
        "stage_entered_at": history.entered,
        "last_heartbeat_at": history.heartbeat,
    }
