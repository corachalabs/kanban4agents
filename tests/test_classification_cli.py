"""Verify classification decisions through the public CLI and its event history."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts/kanban.py"
CREATE = (
    "create",
    "Update the guide",
    "--actor",
    "ai:ember",
    "--accept",
    "Examples current",
    "--next",
    "Check examples",
)
REASON = "Only the guide changes"


class ClassificationCLITests(unittest.TestCase):
    def configure(self, mode):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.mode = mode
        (self.project / ".kanban4agents.toml").write_text(
            f"""
[project]
name = "Atlas"
profile = "software"

[board]
backend = "sqlite"

[classification]
mode = "{mode}"
fallback = "production"
allow_override = false

[types.docs]
profile = "minimal"
description = "Documentation only"

[types.fix]
profile = "production"
description = "Live changes"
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

    def preview(self, args, reason=REASON, fallback=False):
        plan = self.call(*args)
        self.assertFalse(plan["applied"])
        self.assertTrue(plan["token"])
        self.assertIs(plan["confirmation_required"], self.mode == "assisted")
        card = plan["card"]
        self.assertEqual(card["type"], None if fallback else "docs")
        self.assertEqual(card["profile"], "production" if fallback else "minimal")
        decision = card["classification"]
        self.assertEqual(decision["mode"], self.mode)
        self.assertEqual(decision["actor"], "ai:ember")
        self.assertEqual(decision["reason"], reason)
        self.assertIs(decision["fallback_used"], fallback)
        self.assertIsNone(decision["confirmed_by"])
        return plan

    def apply_and_check_history(self, args, plan, confirmer=None):
        confirmation = ["--confirmed-by", confirmer] if confirmer else []
        receipt = self.call(*args, "--apply", plan["token"], *confirmation)
        self.assertTrue(receipt["applied"])
        expected = dict(plan["card"]["classification"], confirmed_by=confirmer)
        card = receipt["card"]
        self.assertEqual(card["classification"], expected)
        self.assertEqual(card["profile"], plan["card"]["profile"])
        self.assertEqual(card["type"], plan["card"]["type"])
        stored = self.call("show", str(card["id"]))
        self.assertEqual(stored["card"], card)
        self.assertEqual(stored["history"][0]["classification"], expected)

    def test_explicit_requires_type_and_reason(self):
        self.configure("explicit")
        types = self.call("profiles")["types"]
        self.assertEqual(types["docs"]["description"], "Documentation only")
        self.assertIn("error", self.call(*CREATE, "--reason", REASON, error=True))
        self.assertIn("error", self.call(*CREATE, "--type", "docs", error=True))
        args = (*CREATE, "--type", "docs", "--reason", REASON)
        self.apply_and_check_history(args, self.preview(args))

    def test_assisted_requires_human_confirmation_before_writing(self):
        self.configure("assisted")
        args = (*CREATE, "--suggest", "docs", "--reason", REASON)
        plan = self.preview(args)
        for confirmation in (
            [],
            ["--confirmed-by", "ai:other"],
            ["--confirmed-by", "ai:ember"],
        ):
            with self.subTest(confirmation=confirmation):
                result = self.call(
                    *args, "--apply", plan["token"], *confirmation, error=True
                )
                self.assertIn("error", result)
        self.assertEqual(self.call("board", "--all")["cards"], [])
        self.apply_and_check_history(args, plan, "human:pat")

    def test_automatic_requires_an_explained_suggestion(self):
        self.configure("automatic")
        self.assertIn(
            "error",
            self.call(*CREATE, "--type", "docs", "--reason", REASON, error=True),
        )
        self.assertIn("error", self.call(*CREATE, "--suggest", "docs", error=True))
        args = (*CREATE, "--suggest", "docs", "--reason", REASON)
        self.apply_and_check_history(args, self.preview(args))

    def test_ambiguity_uses_production_and_preserves_confirmation_policy(self):
        reason = "The change may also affect live behavior"
        args = (*CREATE, "--ambiguous", "--reason", reason)
        for mode, confirmer in (("assisted", "human:pat"), ("automatic", None)):
            with self.subTest(mode=mode):
                self.configure(mode)
                plan = self.preview(args, reason, fallback=True)
                if mode == "assisted":
                    self.assertIn(
                        "error", self.call(*args, "--apply", plan["token"], error=True)
                    )
                self.apply_and_check_history(args, plan, confirmer)
