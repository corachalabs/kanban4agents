"""Local checks for exact staleness boundaries across UTC offsets."""

from datetime import datetime, timedelta, timezone

from hypothesis import given, settings, strategies as st

from kanban4agents import staleness
from kanban4agents.profiles import parse

UTC_OFFSETS = st.integers(-12 * 60, 14 * 60).map(
    lambda minutes: timezone(timedelta(minutes=minutes))
)


@settings(max_examples=100, derandomize=True, deadline=None)
@given(
    idle_minutes=st.integers(1, 7 * 24 * 60),
    gap_seconds=st.integers(1, 7 * 24 * 3600),
    event_zone=UTC_OFFSETS,
    evaluation_zone=UTC_OFFSETS,
)
def test_thresholds_follow_elapsed_time(
    idle_minutes, gap_seconds, event_zone, evaluation_zone
):
    stalled_seconds = idle_minutes * 60 + gap_seconds
    config = parse(
        'project.name = "Atlas"\n'
        'board.backend = "sqlite"\n'
        'staleness.mode = "observe"\n'
        f'staleness.idle_after = "{idle_minutes}m"\n'
        f'staleness.stalled_after = "{stalled_seconds}s"\n'
    )
    card = {"profile": "minimal", "stage": "Doing", "owner": None}
    policy = staleness.for_card(config, card)
    anchor = datetime(2026, 12, 31, 23, 59, 59, 500000, tzinfo=timezone.utc)
    since = anchor.astimezone(event_zone)

    for signal, duration in (
        ("idle", timedelta(minutes=idle_minutes)),
        ("stalled", timedelta(seconds=stalled_seconds)),
    ):
        boundary = (anchor + duration).astimezone(evaluation_zone)
        for delta in (-1, 0, 1):
            now = boundary + timedelta(microseconds=delta)
            reached = staleness.threshold_reached(
                policy, signal, since, evaluated_at=now
            )
            assert reached == (delta >= 0), (signal, delta)
