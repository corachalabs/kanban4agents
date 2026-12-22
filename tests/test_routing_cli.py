"""Exercise per-card routes through the CLI on a single local board."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts/kanban.py"
PRODUCTION_GATES = [
    "tests",
    "review",
    "integration",
    "documentation",
    "production",
    "cleanup",
]
OWNER = ["--actor", "ai:milo"]


class RoutingCLITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        (self.project / ".kanban4agents.toml").write_text(
            """
[project]
name = "Atlas"

[board]
backend = "sqlite"

[profiles.hotfix]
extends = "production"
stages = ["Backlog", "Doing", "Release"]

[profiles.research]
extends = "minimal"
required = ["report"]

[routing]
default = "production"
research = "research"
hotfix = "hotfix"
""",
            encoding="utf-8",
        )

    def call(self, *args, error=False):
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "--root", str(self.project), *args],
            cwd=self.project,
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 1 if error else 0, result.stderr)
        return json.loads(result.stderr if error else result.stdout)

    def commit(self, *args):
        preview = self.call(*args)
        self.assertFalse(preview["applied"])
        receipt = self.call(*args, "--apply", preview["token"])
        self.assertTrue(receipt["applied"])
        self.assertEqual(receipt["card"], preview["card"])
        return receipt["card"]

    def assert_route(self, card, kind, profile, stages, required):
        self.assertEqual(card["type"], kind)
        self.assertEqual(card["profile"], profile)
        self.assertEqual(card["stages"], stages)
        self.assertEqual(card["stage"], stages[0])
        self.assertEqual(card["required"], required)
        self.assertEqual(
            card["missing"], ["A1"] + ["gate:" + gate for gate in required]
        )

    def test_profiles_explains_effective_rules_without_creating_a_board(self):
        policies = self.call("profiles")
        self.assertEqual(policies["default"]["profile"], "production")
        self.assertEqual(policies["types"]["hotfix"]["required"], PRODUCTION_GATES)
        self.assertEqual(policies["types"]["research"]["required"], ["report"])
        self.assertFalse((self.project / ".kanban4agents").exists())

    def test_research_delivery_unlocks_default_production_card(self):
        research = self.commit(
            "create",
            "Compare parsers",
            "--type",
            "research",
            *OWNER,
            "--accept",
            "Timings compared",
            "--next",
            "Run benchmark",
        )
        self.assert_route(
            research, "research", "research", ["Backlog", "Ready", "Doing"], ["report"]
        )
        release = self.commit(
            "create",
            "Ship parser",
            "--priority",
            "P0",
            "--depends-on",
            "1",
            "--accept",
            "Release verified",
            "--next",
            "Check report",
            *OWNER,
        )
        self.assert_route(
            release,
            None,
            "production",
            ["Backlog", "Ready", "Doing", "Review", "Testing", "Release"],
            PRODUCTION_GATES,
        )
        self.assertEqual(release["waiting_for"], [1])
        self.assertEqual(self.call("board")["cards"], [release, research])
        self.assertEqual(self.call("next")["card"], research)
        self.commit("claim", "1", *OWNER)
        self.commit("move", "1", "Ready", *OWNER)
        self.commit("move", "1", "Doing", *OWNER)
        self.commit("prove", "1", "A1", "Benchmark 17 compared both parsers", *OWNER)
        self.assertIn(
            "gate:report", self.call("deliver", "1", *OWNER, error=True)["error"]
        )
        self.commit(
            "prove", "1", "gate:report", "Report 17 includes the timing table", *OWNER
        )
        delivered = self.commit("deliver", "1", *OWNER)
        self.assertEqual(delivered["outcome"], "Delivered")
        self.assertEqual(self.call("show", "1")["card"], delivered)
        self.assertEqual(self.call("next")["card"], dict(release, waiting_for=[]))

    def test_hotfix_shortens_stages_but_keeps_production_gates(self):
        fix = self.commit(
            "create",
            "Fix CSV sort",
            "--type",
            "hotfix",
            "--accept",
            "2 before 10",
            "--next",
            "Test sort",
            *OWNER,
        )
        self.assert_route(
            fix, "hotfix", "hotfix", ["Backlog", "Doing", "Release"], PRODUCTION_GATES
        )
        self.assertEqual(self.call("show", "1")["card"], fix)
        self.commit("claim", "1", *OWNER)
        self.assertIn("error", self.call("move", "1", "Ready", *OWNER, error=True))
        self.commit("move", "1", "Doing", *OWNER)
        self.commit("move", "1", "Release", *OWNER)
        self.commit("prove", "1", "A1", "Fixture 17 returned 2,10", *OWNER)
        review = ["prove", "1", "gate:review", "Approved in review 42"]
        self.assertIn("independent", self.call(*review, *OWNER, error=True)["error"])
        reviewed = self.commit(*review, "--actor", "human:pat")
        self.assertNotIn("gate:review", reviewed["missing"])
        error = self.call("deliver", "1", *OWNER, error=True)["error"]
        self.assertIn("gate:production", error)
        self.assertIn("gate:cleanup", error)

    def test_unknown_type_cannot_select_an_unrouted_profile_or_fall_back(self):
        for kind in ("hotifx", "minimal", "default"):
            with self.subTest(kind=kind):
                result = self.call(
                    "create",
                    "Fix sort",
                    "--type",
                    kind,
                    "--accept",
                    "Sorted",
                    "--next",
                    "Test",
                    *OWNER,
                    error=True,
                )
                self.assertIn("error", result)
        for first in ("hotfix", "typo"):
            result = self.call(
                "create",
                "Fix sort",
                "--type",
                first,
                "--type",
                "research",
                "--accept",
                "Sorted",
                "--next",
                "Test",
                *OWNER,
                error=True,
            )
            self.assertIn("only once", result["error"])
        self.assertEqual(self.call("board", "--all")["cards"], [])
