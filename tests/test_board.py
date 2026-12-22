import concurrent.futures
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts")
)
from kanban4agents import board


class BoardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = self.root / ".kanban4agents.toml"
        self.data = self.root / ".kanban4agents"

    def run_request(self, op, **kwargs):
        return board.run(self.root, dict(op=op, **kwargs))

    def apply(self, op, **kwargs):
        request = dict(op=op, **kwargs)
        plan = board.run(self.root, request)
        self.assertFalse(plan["applied"])
        receipt = board.run(self.root, request, plan["token"])
        self.assertTrue(receipt["applied"])
        return receipt.get("card", receipt)

    def init(self, profile="minimal"):
        self.apply("init", name="Example", profile=profile)

    def create(self, title="Sort dates", **kwargs):
        return self.apply(
            "create",
            title=title,
            actor="human:pat",
            accept=["Oldest first"],
            next="Write a failing test",
            **kwargs,
        )

    def act(self, op, number=1, actor="ai:alex", **kwargs):
        return self.apply(op, id=number, actor=actor, **kwargs)

    def prove(self, key, proof="test run 326 passed", actor="ai:alex"):
        return self.act("prove", key=key, proof=proof, actor=actor)

    def test_preview_has_no_files_and_rejects_mismatched_application(self):
        init = dict(op="init", name="Example")
        token = board.run(self.root, init)["token"]
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(ValueError):
            board.run(self.root, dict(init, name="Another"), token)
        self.init()
        new = dict(
            op="create",
            title="Search",
            accept=["First result"],
            next="Test",
            actor="bot:ci",
        )
        preview = board.run(self.root, new)
        self.assertEqual(self.run_request("board")["cards"], [])
        self.assertFalse(self.data.exists())
        with self.assertRaises(ValueError):
            board.run(self.root, dict(new, actor="human:other"), preview["token"])
        self.assertFalse(self.data.exists())
        board.run(self.root, new, preview["token"])
        self.assertEqual((self.data / ".gitignore").read_text(), "*\n")
        self.act("claim")
        self.assertTrue(board.run(self.root, new, preview["token"])["replayed"])
        self.assertEqual(len(self.run_request("show", id=1)["history"]), 2)
        with self.assertRaises(ValueError):
            board.run(self.root, dict(new, title="Another"), preview["token"])

    def test_ownership_race(self):
        self.init()
        self.create()
        start = threading.Barrier(2)

        def take(who):
            request = dict(op="claim", id=1, actor=who)
            token = board.run(self.root, request)["token"]
            start.wait(timeout=4)
            try:
                board.run(self.root, request, token)
            except ValueError:
                return None
            return who

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            winners = [
                name for name in pool.map(take, ["ai:first", "human:second"]) if name
            ]
        self.assertEqual(len(winners), 1)
        result = self.run_request("show", id=1)
        self.assertEqual(result["card"]["owner"], winners[0])
        self.assertEqual(len(result["history"]), 2)

    def test_unrelated_change_stales_preview(self):
        self.init()
        self.create()
        request = dict(op="claim", id=1, actor="ai:alex")
        token = board.run(self.root, request)["token"]
        self.create("Another change")
        with self.assertRaisesRegex(ValueError, "Stale"):
            board.run(self.root, request, token)
        self.assertIsNone(self.run_request("show", id=1)["card"]["owner"])

    def test_priority_edges_blocker_and_delivery(self):
        self.init()
        self.create(priority="P2")
        self.create("Deploy", priority="P0", depends_on=[1])
        self.create("Document", priority="P1")
        self.assertEqual(self.run_request("next")["card"]["id"], 3)
        self.act(
            "block",
            3,
            reason="Translation missing",
            until="Translated strings available",
        )
        self.assertEqual(self.run_request("next")["card"]["id"], 1)
        with self.assertRaisesRegex(ValueError, "Blocked"):
            self.act("claim", 2)
        self.act("claim")
        self.assertIsNone(self.run_request("next")["card"])
        with self.assertRaises(ValueError):
            self.act("move", stage="Doing")
        self.act("move", stage="Ready")
        self.act("move", stage="Doing")
        with self.assertRaisesRegex(ValueError, "A1"):
            self.act("deliver")
        self.prove("A1")
        result = self.act("deliver")
        self.assertEqual(result["outcome"], "Delivered")
        self.assertIsNone(result["stage"])
        self.assertEqual(self.run_request("next")["card"]["id"], 2)
        self.assertEqual(len(self.run_request("board")["cards"]), 2)
        self.assertEqual(len(self.run_request("board", all=True)["cards"]), 3)
        with self.assertRaises(ValueError):
            self.act("plan", priority="P1")
        self.assertFalse(
            self.act("unblock", 3, reason="Translation received")["blocker"]
        )

    def test_duplicate_and_dependency_cycles(self):
        self.init()
        self.create()
        self.create("Second", depends_on=[1])
        self.create("Third", depends_on=[2])
        for bad in ([1], [3], [999]):
            with self.assertRaises(ValueError):
                self.act("plan", depends_on=bad)
        with self.assertRaises(ValueError):
            self.create(" SORT DATES ")
        with self.assertRaises(ValueError):
            self.create("Incompatible", issue=3)
        self.assertEqual(self.run_request("show", id=1)["card"]["depends_on"], [])

    def test_handoff_and_reviewer_independence(self):
        self.init("software")
        self.create()
        self.act("claim")
        with self.assertRaises(ValueError):
            self.act("move", actor="bot:other", stage="Ready")
        self.act("handoff", to="bot:final", next="Verify sort")
        for stage in ("Ready", "Doing", "Review", "Testing"):
            self.act("move", stage=stage, actor="bot:final")
        self.prove("A1", actor="bot:final")
        self.prove("gate:tests", actor="bot:final")
        with self.assertRaisesRegex(ValueError, "gate:review"):
            self.act("deliver", actor="bot:final")
        for name in ("bot:final", "ai:alex"):
            with self.assertRaisesRegex(ValueError, "independent"):
                self.prove("gate:review", actor=name)
        self.prove("gate:review", "Reviewed change 47", "human:pat")
        moved = self.act(
            "handoff", actor="bot:final", to="human:pat", next="Fix edge case"
        )
        self.assertEqual(moved["missing"], ["gate:review"])
        self.prove("gate:review", "Reviewed change 48", "human:kim")
        self.assertEqual(self.act("deliver", actor="human:pat")["outcome"], "Delivered")

    def test_regression_and_dependency_edits_invalidate_evidence(self):
        self.init()
        self.create()
        self.create("Additional check")
        self.act("claim")
        self.act("move", stage="Ready")
        self.prove("A1")
        self.assertEqual(self.act("move", stage="Backlog")["missing"], ["A1"])
        self.prove("A1")
        self.assertEqual(self.act("plan", depends_on=[2])["missing"], ["A1"])

    def test_configuration_changes_cannot_waive_delivery_policy(self):
        self.init("software")
        self.create()
        self.cfg.write_text('[project]\nname="Example"\n')
        with self.assertRaisesRegex(ValueError, "Configuration"):
            self.act("claim")

    def test_routes_can_change_without_rewriting_existing_cards(self):
        self.init()
        original = self.cfg.read_text()
        self.cfg.write_text(
            original
            + """
[profiles.published]
extends = "software"
stages = ["Draft", "Publish"]
[routing]
article = "published"
"""
        )
        old = self.create(type="article")
        self.cfg.write_text(original + '\n[routing]\narticle = "minimal"\n')
        new = self.create("Second article", type="article")
        self.assertEqual(new["required"], [])
        self.assertEqual(self.run_request("show", id=1)["card"], old)
        self.cfg.write_text(original)
        self.act("claim")
        self.act("move", stage="Publish")
        self.prove("A1")
        with self.assertRaisesRegex(ValueError, "gate:tests"):
            self.act("deliver")
        with self.assertRaisesRegex(ValueError, "independent"):
            self.prove("gate:review")
        self.prove("gate:review", actor="human:pat")
        self.assertIn("gate:review", self.prove("A1", "Updated result")["missing"])
        self.prove("gate:tests")
        self.prove("gate:review", actor="human:pat")
        self.assertEqual(self.act("deliver")["profile"], "published")

    def test_new_routes_invalidate_previews_but_preserve_retries(self):
        self.init()
        original = self.cfg.read_text()
        self.cfg.write_text(original + '\n[routing]\nfix = "software"\n')
        request = dict(
            op="create",
            title="Fix",
            type="fix",
            accept=["Done"],
            next="Test",
            actor="bot:ci",
        )
        preview = board.run(self.root, request)
        self.cfg.write_text(original + '\n[routing]\nfix = "production"\n')
        with self.assertRaisesRegex(ValueError, "Stale"):
            board.run(self.root, request, preview["token"])
        self.assertFalse(self.data.exists())
        token = board.run(self.root, request)["token"]
        board.run(self.root, request, token)
        self.cfg.write_text(original)
        replay = board.run(self.root, request, token)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["card"]["profile"], "production")
        self.assertEqual(replay["original_snapshot"]["type"], "fix")
        with self.assertRaisesRegex(ValueError, "fixed"):
            self.act("plan", type="other", next="Switch type")

    def test_upgrade_legacy_snapshot_without_rerouting_or_rewriting_history(self):
        # A pre-routing board has no staleness table in its original digest.
        self.cfg.write_text('[project]\nname="Example"\nprofile="software"\n')
        base = self.run_request("board")["project"]
        # A pre-routing events row has only the board digest and a plain card snapshot.
        legacy = dict(
            id=1,
            title="Original",
            issue=None,
            acceptance=["Done"],
            priority="P2",
            depends_on=[],
            stage="Testing",
            outcome=None,
            owner="ai:alex",
            owners=["ai:alex"],
            next="Check",
            blocker=None,
            evidence={},
        )
        self.data.mkdir()
        path = self.data / "board.sqlite3"
        with sqlite3.connect(path) as db:
            db.execute(board._SCHEMA)
            db.execute(
                "INSERT INTO events VALUES (1, ?, ?, ?, ?, ?, ?)",
                (
                    "legacy",
                    board.digest(base),
                    "2026-01-01",
                    '{"op":"move"}',
                    1,
                    board.encode(legacy),
                ),
            )
        db.close()
        self.cfg.write_text(
            self.cfg.read_text() + '\n[routing]\ndefault = "minimal"\n'
            '\n[staleness]\nmode = "observe"\n'
        )
        before = path.read_bytes()
        card = self.run_request("show", id=1)["card"]
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(card["profile"], "software")
        observed = self.run_request("show", id=1, clocks_at="2026-01-02T00:00:00Z")
        clocks = observed["clocks"]
        self.assertEqual(clocks["coverage"], "partial")
        self.assertEqual(clocks["issues"], ["invalid_timestamp"])
        self.assertIsNone(clocks["stage_entered_at"])
        self.assertIsNone(clocks["last_progress_at"])
        self.assertIsNone(clocks["last_activity_at"])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.create("New")["profile"], "minimal")
        self.prove("A1")
        with self.assertRaisesRegex(ValueError, "gate:review"):
            self.act("deliver")
        with sqlite3.connect(path) as db:
            saved = db.execute("SELECT snapshot FROM events WHERE seq=1").fetchone()[0]
            self.assertEqual(saved, board.encode(legacy))
        db.close()

    def test_no_following_symlinks(self):
        self.init()
        self.data.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.create()

    def test_custom_labels_and_linked_issue_are_local(self):
        self.cfg.write_text("""
[project]
name = "Studio"
profile = "custom"
provider = "gitlab"
repository = "group/desk"
[workflow]
stages = ["Ideas", "Working"]
priorities = ["Urgent", "Later"]
[delivery]
required = ["field check"]
""")
        self.create(issue=3)
        with self.assertRaises(ValueError):
            self.create("Same issue", issue=3)
        self.act("claim")
        self.act("move", stage="Working")
        self.prove("A1")
        with self.assertRaisesRegex(ValueError, "field check"):
            self.act("deliver")
        self.prove("gate:field check", "Pat verified the result at station 2")
        self.assertEqual(self.act("deliver")["outcome"], "Delivered")

    def test_two_identical_first_writes_are_idempotent(self):
        self.init()
        new = dict(
            op="create",
            title="Search",
            accept=["Found"],
            next="Test",
            actor="human:pat",
        )
        token = board.run(self.root, new)["token"]
        start = threading.Barrier(2)

        def apply_first(_):
            start.wait(timeout=4)
            return board.run(self.root, new, token)

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            receipts = list(pool.map(apply_first, range(2)))
        self.assertEqual(sum(r.get("replayed", False) for r in receipts), 1)
        self.assertEqual(len(self.run_request("show", id=1)["history"]), 1)

    def test_recover_empty_database_without_writing_in_preview(self):
        self.init()
        self.data.mkdir()
        file = self.data / "board.sqlite3"
        file.touch()
        self.assertEqual(self.run_request("board")["cards"], [])
        self.assertEqual(file.stat().st_size, 0)
        self.create()
        self.assertEqual(len(self.run_request("board")["cards"]), 1)
        self.assertTrue((self.data / ".gitignore").exists())

    def test_review_alias_and_changes_to_acceptance(self):
        self.cfg.write_text(
            '[project]\nname="Example"\n[delivery]\nrequired=["Ｒeview","tests"]\n'
        )
        self.create()
        self.act("claim")
        self.prove("A1")
        with self.assertRaisesRegex(ValueError, "independent"):
            self.prove("gate:Ｒeview")
        self.prove("gate:Ｒeview", actor="human:pat")
        self.assertFalse(self.prove("gate:tests")["missing"])
        changed = self.prove("A1", "New acceptance result for run 9")
        self.assertEqual(changed["missing"], ["gate:Ｒeview"])
