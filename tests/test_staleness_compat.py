"""Staleness settings must not change the identity of an alpha.3 board."""

import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts")
)
from kanban4agents import board

LEGACY = '[project]\nname = "Atlas"\n[board]\nbackend = "sqlite"\n'
SETTINGS = {
    "name": "Atlas",
    "profile": "minimal",
    "provider": "local",
    "repository": "",
    "stages": ["Backlog", "Ready", "Doing"],
    "priorities": ["P0", "P1", "P2", "P3"],
    "required": [],
}
CLAIM = {"op": "claim", "actor": "ai:alex", "id": 1}


def legacy_digest(*values):
    # Derive the old pin and preview independently of the current configuration code.
    data = json.dumps(values, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


class StalenessCompatibilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.config = self.root / ".kanban4agents.toml"
        self.config.write_text(LEGACY, encoding="utf-8")
        self.db = self.root / ".kanban4agents" / "board.sqlite3"
        request = dict(
            op="create",
            title="Sort dates",
            actor="human:pat",
            accept=["Oldest first"],
            next="Write a test",
        )
        self.snapshot = dict(
            id=1,
            title="Sort dates",
            issue=None,
            acceptance=["Oldest first"],
            priority="P3",
            depends_on=[],
            type=None,
            profile="minimal",
            stages=SETTINGS["stages"],
            required=[],
            stage="Backlog",
            outcome=None,
            owner=None,
            owners=[],
            next="Write a test",
            blocker=None,
            evidence={},
        )
        self.card = dict(self.snapshot, waiting_for=[], missing=["A1"])
        token = board.run(self.root, request)["token"]
        board.run(self.root, request, token)
        self.original = self.events()
        self.pin = legacy_digest("card-policies-v1", SETTINGS)
        self.assertEqual(self.original[0]["board"], self.pin)

    def events(self):
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            return db.execute("SELECT * FROM events ORDER BY seq").fetchall()

    def test_explicit_board_keeps_history_and_requires_fresh_claim(self):
        self.assertEqual(
            board.run(self.root, {"op": "board"}),
            {
                "project": dict(SETTINGS, board={"backend": "sqlite"}),
                "cards": [self.card],
            },
        )
        snapshot = dict(self.snapshot, owner="ai:alex", owners=["ai:alex"])
        pending = legacy_digest(
            str(self.root), SETTINGS, self.original[0]["token"], CLAIM, snapshot
        )
        with self.assertRaisesRegex(ValueError, "Stale"):
            board.run(self.root, CLAIM, pending)
        self.assertEqual(self.events(), self.original)
        fresh = board.run(self.root, CLAIM)["token"]
        self.assertTrue(board.run(self.root, CLAIM, fresh)["applied"])

    def test_observation_can_be_enabled_and_disabled_without_migrating_events(self):
        before = self.db.read_bytes()
        self.config.write_text(
            LEGACY + '[staleness]\nmode = "observe"\n', encoding="utf-8"
        )
        self.assertEqual(
            board.run(self.root, {"op": "show", "id": 1})["card"], self.card
        )
        token = board.run(self.root, CLAIM)["token"]
        self.assertEqual(self.db.read_bytes(), before)
        claimed = board.run(self.root, CLAIM, token)["card"]
        events = self.events()
        self.assertEqual(events[:-1], self.original)
        self.assertEqual(events[-1]["board"], self.pin)

        for policy in ('[staleness]\nmode = "off"\n', ""):
            with self.subTest(policy=policy):
                self.config.write_text(LEGACY + policy, encoding="utf-8")
                self.assertEqual(
                    board.run(self.root, {"op": "board"})["cards"], [claimed]
                )
                self.assertEqual(self.events(), events)

    def test_observation_does_not_allow_a_different_project(self):
        self.config.write_text(
            LEGACY.replace("Atlas", "Other") + '[staleness]\nmode = "observe"\n',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "Configuration differs"):
            board.run(self.root, {"op": "board"})
        self.assertEqual(self.events(), self.original)

    def test_policy_change_invalidates_pending_writes_but_preserves_replays(self):
        pending = board.run(self.root, CLAIM)["token"]
        self.config.write_text(
            LEGACY + '[staleness]\nmode="observe"\n', encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "Stale"):
            board.run(self.root, CLAIM, pending)
        self.assertEqual(self.events(), self.original)
        applied = board.run(self.root, CLAIM)["token"]
        board.run(self.root, CLAIM, applied)
        events = self.events()
        self.config.write_text(LEGACY, encoding="utf-8")
        self.assertTrue(board.run(self.root, CLAIM, applied)["replayed"])
        self.assertEqual(self.events(), events)
