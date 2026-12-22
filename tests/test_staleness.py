"""Staleness policy resolution and clock boundaries, independent of event collection."""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts")
)
from kanban4agents import staleness
from kanban4agents.profiles import parse, render

PROJECT = 'project.name = "Atlas"\nboard.backend = "sqlite"\n'
SQLITE = {"backend": "sqlite"}
OBSERVE = PROJECT + 'staleness.mode = "observe"\n'


def policy(config, profile="minimal", stage="Doing", owner=None):
    return staleness.for_card(
        config, {"profile": profile, "stage": stage, "owner": owner}
    )


class PolicyTests(unittest.TestCase):
    def test_only_new_boards_default_to_observe(self):
        self.assertEqual(
            policy(parse(render({"name": "Atlas"}, SQLITE))),
            {
                "mode": "observe",
                "idle_after_seconds": 86400,
                "stalled_after_seconds": 259200,
            },
        )
        for source in (
            PROJECT,
            render({"name": "Atlas"}, SQLITE, staleness="off"),
            PROJECT + 'staleness.mode="off"\nstaleness.actors.ai.idle_after="1s"',
        ):
            config = parse(source)
            self.assertEqual(config["board"], {"backend": "sqlite"})
            self.assertEqual(policy(config, owner="ai:alex"), {"mode": "off"})
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            render({"name": "Atlas"}, SQLITE, staleness="recover")

    def test_precedence_is_per_field_and_uses_saved_profile(self):
        config = parse(
            OBSERVE
            + """
            profiles.short.extends = "work"
            profiles.work.extends = "software"
            routing.default = "short"
            staleness.idle_after = "8h"
            staleness.stalled_after = "2d"
            staleness.profiles.software.idle_after = "4h"
            staleness.profiles.work.stalled_after = "1d"
            staleness.profiles.short.idle_after = "2h"
            staleness.stages.Review.idle_after = "90m"
            staleness.actors.ai.idle_after = "30m"
            staleness.actors.bot.stalled_after = "10h"
            staleness.actors.human.idle_after = "3h"
        """
        )
        for profile, stage, owner, idle, stalled in (
            ("minimal", "Doing", None, 28800, 172800),
            ("software", "Doing", None, 14400, 172800),
            ("work", "Doing", None, 14400, 86400),
            ("short", "Doing", None, 7200, 86400),
            ("short", "Review", None, 5400, 86400),
            ("short", "Review", "ai:alex", 1800, 86400),
            ("short", "Review", "bot:ci", 5400, 36000),
            ("short", "Review", "human:pat", 10800, 86400),
            ("retired", "OldStage", None, 28800, 172800),
        ):
            with self.subTest(profile=profile, stage=stage, owner=owner):
                self.assertEqual(
                    policy(config, profile, stage, owner),
                    {
                        "mode": "observe",
                        "idle_after_seconds": idle,
                        "stalled_after_seconds": stalled,
                    },
                )

    def test_stage_names_follow_configured_routes_and_custom_workflows(self):
        config = parse(
            OBSERVE
            + """
            routing.ship = "production"
            profiles.research.extends = "minimal"
            profiles.research.stages = ["Gather", "Review notes"]
            staleness.stages.Release.idle_after = "3s"
            staleness.stages."Review notes".idle_after = "1h"
        """
        )
        self.assertEqual(
            policy(config, "production", "Release")["idle_after_seconds"], 3
        )
        self.assertEqual(
            policy(config, "research", "Review notes")["idle_after_seconds"], 3600
        )

    def test_reject_invalid_settings_even_when_disabled(self):
        for mode in ('"remind"', '"escalate"', '"recover"', "true", "[]", '"Observe"'):
            with (
                self.subTest(mode=mode),
                self.assertRaisesRegex(ValueError, "Unsupported"),
            ):
                parse(PROJECT + "staleness.mode=" + mode)
        for fragment in (
            "staleness=false",
            "staleness.idle_after=3",
            "staleness.typo=true",
            "staleness.profiles=[]",
            'staleness.stages.Release.idle_after="1h"',
            'staleness.stages.Delivered.idle_after="1h"',
            "staleness.actors.ai=false",
            'staleness.actors.agent.idle_after="2h"',
            'staleness.profiles.missing.idle_after="2h"',
            'staleness.actors.ai.mode="observe"',
            'staleness.stages.Doing.stall_after="1d"',
        ):
            with self.subTest(fragment=fragment), self.assertRaises(ValueError):
                parse(PROJECT + 'staleness.mode="off"\n' + fragment)
        for duration in (
            "true",
            "1",
            "1.5",
            '""',
            '"0h"',
            '"-1d"',
            '"2.5d"',
            '"1h30m"',
            '"1m "',
            '"1H"',
            '"1"',
            '"9999999999d"',
            '"123456789012345s"',
        ):
            with (
                self.subTest(duration=duration),
                self.assertRaisesRegex(ValueError, "duration"),
            ):
                parse(OBSERVE + "staleness.stalled_after=" + duration)

    def test_reject_inconsistent_thresholds_across_layers(self):
        for fragment in (
            'staleness.idle_after="72h"',
            'staleness.stalled_after="10h"',
            'profiles.branch.extends="minimal"\nstaleness.profiles.minimal.idle_after="2d"\n'
            'staleness.profiles.branch.stalled_after="40h"',
            'staleness.stages.Doing.stalled_after="2d"\nstaleness.actors.bot.idle_after="50h"',
            'staleness.profiles.minimal.idle_after="2d"\nstaleness.stages.Ready.stalled_after="47h"',
        ):
            with (
                self.subTest(fragment=fragment),
                self.assertRaisesRegex(ValueError, "shorter"),
            ):
                parse(OBSERVE + fragment)

    def test_validate_saved_stages_after_a_profile_change(self):
        source = (
            OBSERVE
            + """
            routing.default = "software"
            profiles.quick.extends = "minimal"
            staleness.profiles.quick.idle_after = "48h"
            staleness.stages.Review.stalled_after = "60h"
        """
        )
        # A quick card created under an older workflow can still be in Review.
        self.assertEqual(
            policy(parse(source), "quick", "Review")["stalled_after_seconds"], 216000
        )
        with self.assertRaisesRegex(ValueError, "profile=quick, stage=Review"):
            parse(source.replace('"60h"', '"36h"'))


class ClockTests(unittest.TestCase):
    def test_exact_thresholds_with_explicit_evaluation_time(self):
        settings = policy(
            parse(OBSERVE + 'staleness.idle_after="30s"\nstaleness.stalled_after="2m"')
        )
        recorded = datetime(2026, 12, 31, 23, 59, 45, 500000, timezone.utc)
        for signal, seconds in (("idle", 30), ("stalled", 120)):
            boundary = (recorded + timedelta(seconds=seconds)).astimezone(
                timezone(timedelta(hours=2))
            )
            for delta in (-1, 0, 1):
                with self.subTest(signal=signal, delta=delta):
                    now = boundary + timedelta(microseconds=delta)
                    self.assertEqual(
                        staleness.threshold_reached(
                            settings, signal, recorded, evaluated_at=now
                        ),
                        delta >= 0,
                    )
        self.assertFalse(
            staleness.threshold_reached(
                {"mode": "off"},
                "idle",
                recorded,
                evaluated_at=recorded + timedelta(days=30),
            )
        )

    def test_reject_naive_and_future_timestamps(self):
        aware = datetime(2026, 1, 1, tzinfo=timezone.utc)
        naive = aware.replace(tzinfo=None)
        for since, now in (
            (naive, aware),
            (aware, naive),
            (aware + timedelta(seconds=1), aware),
        ):
            with self.subTest(since=since, now=now), self.assertRaises(ValueError):
                staleness.threshold_reached(
                    policy(parse(OBSERVE)), "idle", since, evaluated_at=now
                )
