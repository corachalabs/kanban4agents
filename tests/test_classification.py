"""Classification policy, confirmation receipts and immutable creation history."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts")
)
from kanban4agents import board, profiles

CONFIG = """
[project]
name = "Studio"
profile = "software"
[board]
backend = "sqlite"
[classification]
mode = "automatic"
fallback = "production"
allow_override = false
[types.docs]
profile = "minimal"
description = "Written guides only"
keywords = ["manual", "user guide", "C++"]
[types.fix]
profile = "production"
description = "Change the live service"
keywords = ["deploy", "live service"]
"""


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.path = self.root / ".kanban4agents.toml"
        self.path.write_text(CONFIG)

    def create(self, **options):
        return {
            "op": "create",
            "title": "Check dates",
            "accept": ["Verified"],
            "actor": "ai:milo",
            "next": "Verify dates",
            **options,
        }

    def preview(self, **options):
        return board.run(self.root, self.create(**options))

    def apply(self, request, **confirmation):
        plan = board.run(self.root, request)
        return board.run(self.root, {**request, **confirmation}, plan["token"])["card"]

    def test_keyword_rules_are_literal_and_case_insensitive(self):
        for field in (
            {"title": "Fix the MANUAL"},
            {"accept": ["User guide updated"]},
            {"title": "Ｃ++ examples"},
        ):
            with self.subTest(field=field):
                result = self.preview(**field)["card"]
                self.assertEqual(result["type"], "docs")
                decision = result["classification"]
                self.assertEqual(decision["source"], "rules")
                self.assertIn("docs", decision["reason"])
                self.assertEqual(list(decision["keyword_matches"]), ["docs"])
        self.assertIsNone(self.preview(title="Manually check facts")["card"]["type"])
        card = self.preview(title="Manual", suggest=" docs ", reason="Guide only")[
            "card"
        ]
        self.assertEqual(card["type"], "docs")
        self.assertFalse(card["classification"]["fallback_used"])

    def test_ambiguity_conflict_and_no_match_never_use_a_weaker_default(self):
        for fields in (
            {},
            {"title": "Update manual", "accept": ["Deploy complete"]},
            {"title": "Deploy", "suggest": "docs", "reason": "Manual only"},
            {"title": "Update manual", "ambiguous": True, "reason": "Scope unclear"},
        ):
            with self.subTest(fields=fields):
                result = self.preview(**fields)["card"]
                self.assertIsNone(result["type"])
                self.assertEqual(result["profile"], "production")
                self.assertTrue(result["classification"]["fallback_used"])
                self.assertTrue(result["classification"]["fallback_reason"])
                self.assertIn("gate:production", result["missing"])
        self.assertFalse((self.root / ".kanban4agents").exists())

    def test_fallback_enforces_delivery_after_reconfiguration(self):
        original = self.apply(self.create(ambiguous=True, reason="Unclear scope"))
        self.path.write_text(
            'project.name="Studio"\nproject.profile="software"\nboard.backend="sqlite"'
        )
        actor = {"actor": "ai:dev", "id": 1}
        self.apply(dict(op="claim", **actor))
        for stage in original["stages"][1:]:
            self.apply(dict(op="move", stage=stage, **actor))
        self.apply(dict(op="prove", key="A1", proof="Acceptance run 17", **actor))
        with self.assertRaisesRegex(ValueError, "gate:production"):
            board.run(self.root, dict(op="deliver", **actor))
        show = board.run(self.root, dict(op="show", id=1))
        self.assertEqual(show["card"]["classification"], original["classification"])
        self.assertEqual(
            show["history"][0]["classification"], original["classification"]
        )
        self.assertTrue(all("classification" not in e for e in show["history"][1:]))

    def test_confirmation_is_bound_to_proposal_actor_rules_and_history(self):
        assisted = CONFIG.replace('"automatic"', '"assisted"')
        self.path.write_text(assisted)
        request = self.create(
            suggest="docs", reason="Only guide edits", actor="human:pat"
        )
        token = board.run(self.root, request)["token"]
        approval = dict(request, confirmed_by="human:kim")
        with self.assertRaises(ValueError):
            board.run(self.root, approval)
        for change in (
            {"reason": "Other scope"},
            {"suggest": "fix"},
            {"actor": "ai:milo"},
            {"confirmed_by": "human:pat"},
            {"confirmed_by": "bot:ci"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                board.run(self.root, {**approval, **change}, token)
        self.path.write_text(
            assisted.replace("Written guides only", "All documentation")
        )
        with self.assertRaisesRegex(ValueError, "Stale"):
            board.run(self.root, approval, token)
        self.assertFalse((self.root / ".kanban4agents").exists())
        self.path.write_text(assisted)
        board.run(self.root, approval, token)
        self.assertTrue(board.run(self.root, approval, token)["replayed"])
        with self.assertRaisesRegex(ValueError, "different request"):
            board.run(self.root, dict(approval, confirmed_by="human:new"), token)
        self.assertEqual(
            len(board.run(self.root, {"op": "show", "id": 1})["history"]), 1
        )

    def test_change_of_type_preserves_proposal_and_requires_human_approval(self):
        request = self.create(
            suggest="docs",
            reason="Initial guide request",
            override_type="fix",
            override_reason="The endpoint is in scope",
        )
        with self.assertRaisesRegex(ValueError, "override"):
            board.run(self.root, request)
        self.path.write_text(CONFIG.replace("false", "true"))
        plan = board.run(self.root, request)
        self.assertTrue(plan["confirmation_required"])
        with self.assertRaisesRegex(ValueError, "confirmed-by"):
            board.run(self.root, request, plan["token"])
        card = self.apply(request, confirmed_by="human:lead")
        self.assertEqual(card["profile"], "production")
        decision = card["classification"]
        self.assertEqual(decision["suggested_type"], "docs")
        self.assertEqual(decision["reason"], request["reason"])
        self.assertEqual(decision["override_reason"], request["override_reason"])
        self.assertEqual(decision["type"], "fix")
        self.assertEqual(decision["confirmed_by"], "human:lead")
        with self.assertRaisesRegex(ValueError, "override"):
            self.preview(
                ambiguous=True,
                reason="Unclear scope",
                override_type="docs",
                override_reason="Shorter workflow",
            )

    def test_reject_invalid_or_weaker_settings(self):
        for original, replacement in (
            ('mode = "automatic"', 'mode = "manual"'),
            ("false", '"false"'),
            ('fallback = "production"', ""),
            ('fallback = "production"', 'fallback = "missing"'),
            ('fallback = "production"', 'fallback = "software"'),
            ("[types.docs]", "[types.default]"),
            ("[types.fix]", "[types.Docs]"),
            ('"Written guides only"', '" "'),
            ('profile = "minimal"', 'profile = "missing"'),
            ('"manual", "user guide"', '"manual", "MANUAL"'),
            ("keywords =", "pattern ="),
        ):
            with (
                self.subTest(original=original, replacement=replacement),
                self.assertRaises(ValueError),
            ):
                profiles.parse(CONFIG.replace(original, replacement))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            profiles.parse(CONFIG + '\n[routing]\ndocs="production"')
        with self.assertRaisesRegex(ValueError, "allow_override"):
            profiles.parse(
                CONFIG.replace('"automatic"', '"explicit"').replace("false", "true")
            )

    def test_assisted_confirmation_stales_when_another_card_is_created(self):
        self.path.write_text(CONFIG.replace('"automatic"', '"assisted"'))
        self.apply(self.create(title="First"), confirmed_by="human:pat")
        pending = self.create(title="Next", suggest="docs", reason="Handbook")
        token = board.run(self.root, pending)["token"]
        with self.assertRaisesRegex(ValueError, "confirmed-by"):
            board.run(self.root, pending, token)
        self.apply(self.create(title="Another"), confirmed_by="human:pat")
        with self.assertRaisesRegex(ValueError, "Stale"):
            board.run(self.root, dict(pending, confirmed_by="human:pat"), token)
        self.assertEqual(len(board.run(self.root, {"op": "board"})["cards"]), 2)

    def test_named_fallback_and_existing_routes(self):
        self.path.write_text(
            CONFIG.replace('fallback = "production"', 'fallback = "strict"')
            + """
[profiles.strict]
extends = "production"
required = ["tests", "review", "integration", "documentation", "production", "cleanup", "audit"]
[routing]
check = "strict"
"""
        )
        self.assertEqual(self.preview()["card"]["profile"], "strict")
        self.assertIn("gate:audit", self.preview()["card"]["missing"])
        self.assertEqual(
            self.preview(suggest="check", reason="Audit requested")["card"]["type"],
            "check",
        )

    def test_bad_arguments_cannot_silently_change_routes(self):
        for fields in (
            {"suggest": "typo", "reason": "Typo"},
            {"suggest": "docs", "reason": " "},
            {"reason": "Missing suggestion"},
            {"suggest": "docs", "ambiguous": True, "reason": "Both"},
            {"ambiguous": True},
            {"type": "docs", "reason": "Skip rules"},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.preview(**fields)
        with self.assertRaises(ValueError):
            self.apply(self.create(), confirmed_by="human:pat")
        self.path.write_text(
            'project.name="Studio"\nboard.backend="sqlite"\nrouting.docs="minimal"'
        )
        with self.assertRaises(ValueError):
            self.preview(suggest="docs", reason="Should fail")
        self.assertNotIn("classification", self.preview(type="docs")["card"])
