"""Check equivalent durations through the public policy parser."""

import pytest

from kanban4agents import staleness
from kanban4agents.profiles import parse


@pytest.mark.parametrize("duration", ["172800s", "2880m", "48h", "2d"])
def test_two_day_idle_threshold(duration):
    config = parse(
        'project.name = "Atlas"\n'
        'board.backend = "sqlite"\n'
        'staleness.mode = "observe"\n'
        f'staleness.idle_after = "{duration}"\n'
    )
    card = {"profile": "minimal", "stage": "Doing", "owner": None}
    assert staleness.for_card(config, card)["idle_after_seconds"] == 172800
