import sys
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts")
)

from kanban4agents.profiles import PROFILES, card_policy, parse, render

BOARD = 'board.backend = "sqlite"\n'
SQLITE = {"backend": "sqlite"}
PROJECT = BOARD + 'project.name = "Atlas"\n'


class ProfileTests(unittest.TestCase):
    def test_minimal_defaults_are_independent(self):
        config = parse(PROJECT)
        self.assertEqual(
            config,
            {
                "name": "Atlas",
                "board": {"backend": "sqlite"},
                "profile": "minimal",
                "provider": "local",
                "repository": "",
                "stages": ["Backlog", "Ready", "Doing"],
                "priorities": ["P0", "P1", "P2", "P3"],
                "required": [],
            },
        )
        config["stages"].pop()
        config["required"].append("tests")
        self.assertEqual(parse(PROJECT)["stages"][-1], "Doing")
        self.assertEqual(parse(PROJECT)["required"], [])

    def test_round_trip_profiles_and_quoted_project_names(self):
        name = 'R&D "Ångström" 🛰'
        self.assertEqual(
            set(PROFILES), {"minimal", "software", "open-source", "production"}
        )
        for key in PROFILES:
            with self.subTest(key=key):
                source = render({"name": name, "profile": key}, SQLITE)
                self.assertNotIn("repository", source)
                config = parse(source)
                self.assertEqual(config["name"], name)
                self.assertEqual(config["board"], {"backend": "sqlite"})
                self.assertEqual(config["profile"], key)
                self.assertEqual(config["stages"], PROFILES[key]["stages"])
                self.assertEqual(config["required"], PROFILES[key]["required"])
        self.assertEqual(
            parse(render({"name": name, "profile": "software"}, SQLITE))["required"],
            ["tests", "review"],
        )
        self.assertIn(
            "cleanup",
            parse(render({"name": name, "profile": "production"}, SQLITE))["required"],
        )

    def test_custom_labels_and_order(self):
        config = parse("""
            [board]
            backend = "sqlite"
            [project]
            name = "Atelier"
            profile = "custom"
            [workflow]
            stages = ["Ideas", "En curso", "Revisión"]
            priorities = ["Urgent", "Normal"]
            [delivery]
            required = ["peer-review", "release.notes"]
        """)
        self.assertEqual(config["stages"], ["Ideas", "En curso", "Revisión"])
        self.assertEqual(config["priorities"], ["Urgent", "Normal"])
        self.assertEqual(config["required"], ["peer-review", "release.notes"])

    def test_override_does_not_replace_other_defaults(self):
        config = parse(
            PROJECT + 'project.profile="software"\nworkflow.stages=["Draft"]'
        )
        self.assertEqual(config["stages"], ["Draft"])
        self.assertEqual(config["required"], ["tests", "review"])

    def test_multi_level_inheritance_and_forward_references(self):
        config = parse("""
            [board]
            backend = "sqlite"
            [project]
            name = "Atelier"
            profile = "software"
            [delivery]
            required = ["tests", "review", "audit"]
            [profiles.quick]
            extends = "release"
            stages = ["Plan", "Ship"]
            [profiles.release]
            extends = "software"
            [profiles.study]
            extends = "quick"
            required = ["sources"]
            [routing]
            fix = "quick"
            analysis = "study"
        """)
        self.assertEqual(card_policy(config)["profile"], "software")
        fix = card_policy(config, "fix")
        self.assertEqual(
            fix,
            {
                "profile": "quick",
                "type": "fix",
                "stages": ["Plan", "Ship"],
                "required": ["tests", "review", "audit"],
            },
        )
        study = card_policy(config, "analysis")
        self.assertEqual(study["stages"], fix["stages"])
        self.assertEqual(study["required"], ["sources"])
        fix["required"].clear()
        self.assertIn("audit", card_policy(config, "fix")["required"])
        self.assertNotIn("audit", PROFILES["software"]["required"])

    def test_named_base_and_explicit_empty_gates(self):
        config = parse("""
            board.backend = "sqlite"
            project.name = "Atelier"
            project.profile = "editorial"
            profiles.editorial.stages = ["Draft", "Publish"]
            profiles.editorial.required = ["check"]
            profiles.notes.extends = "editorial"
            profiles.notes.required = []
            routing.memo = "notes"
        """)
        self.assertEqual(card_policy(config)["required"], ["check"])
        self.assertEqual(card_policy(config, "memo")["stages"], ["Draft", "Publish"])
        self.assertEqual(card_policy(config, "memo")["required"], [])

    def test_custom_project_policy_can_be_extended(self):
        config = parse("""
            board.backend = "sqlite"
            project.name = "Atelier"
            project.profile = "custom"
            workflow.stages = ["Draft"]
            delivery.required = ["check"]
            profiles.short.extends = "custom"
            routing.default = "short"
        """)
        self.assertEqual(
            card_policy(config),
            {
                "type": None,
                "profile": "short",
                "stages": ["Draft"],
                "required": ["check"],
            },
        )

    def test_reject_invalid_routes_and_inheritance_even_for_unused_profiles(self):
        for fragment in [
            "profiles = []",
            'profiles.a = "minimal"',
            'profiles.a.stages = ["Draft"]',
            'profiles.a.extends = "absent"',
            'profiles.a.extends = ["software"]',
            'profiles.a.extends = "a"',
            'profiles.a.extends = "b"\nprofiles.b.extends = "a"',
            'profiles.a.extends = "software"\nprofiles.a.priorities = ["special"]',
            'profiles.a.extends = "minimal"\nprofiles.a.stages = ["Delivered"]',
            'profiles.a.extends = "software"\nprofiles.a.required = ["test","TEST"]',
            'profiles.minimal.extends = "software"',
            'profiles.Production.extends = "minimal"',
            'profiles.custom.extends = "minimal"',
            "routing = []",
            'routing.default = "ghost"',
            'project.profile="a"\nprofiles.a.extends="minimal"\nprofiles.a.required="review"\ndelivery.required=[]',
            'routing.fix = "missing"',
            "routing.fix = {}",
            'routing.Default = "minimal"',
            'routing.fix = "minimal"\nrouting."Ｆix" = "production"',
        ]:
            with self.subTest(fragment=fragment), self.assertRaises(ValueError):
                parse(PROJECT + fragment)

    def test_provider_repositories(self):
        for provider, repo in [("github", "org/name"), ("gitlab", "org/sub/name")]:
            with self.subTest(provider=provider):
                config = parse(
                    render(
                        dict(
                            name="Atlas",
                            profile="open-source",
                            provider=provider,
                            repository=repo,
                        ),
                        SQLITE,
                    )
                )
                self.assertEqual(config["board"], {"backend": "sqlite"})
                self.assertEqual(
                    (config["provider"], config["repository"]), (provider, repo)
                )
                for bad in [
                    "",
                    "-o/config",
                    "org/../name",
                    "https://example.org/org/name",
                ]:
                    with self.assertRaises(ValueError):
                        render(
                            dict(
                                name="Atlas",
                                profile="software",
                                provider=provider,
                                repository=bad,
                            ),
                            SQLITE,
                        )

    def test_invalid_or_ambiguous_values(self):
        for fragment in [
            'project.profile="custom"',
            'project.profile="custom"\nworkflow.stages=["A"]',
            'project.profile="custom"\ndelivery.required=[]',
            'project.profile="unknown"',
            "project.profile=[]",
            'project.name="Twice"',
            'project.provider="GitHub"',
            'project.repository="org/name"',
            'project.token="secret"',
            "project.provider=false",
            'workflow="Ready"',
            "workflow.priorities=[]",
            "workflow.stages=[]",
            'workflow.stages=["doing","Doing"]',
            'workflow.stages=["DELIVERED"]',
            'workflow.stages=["Ｄelivered"]',
            'workflow.priorities=["P0","p0"]',
            'workflow.stages=["--apply"]',
            'workflow.stages=["Ready ","Ready"]',
            'delivery.required=["test","TEST"]',
            'delivery.required=[""]',
            "delivery.required=[1]",
            'delivery.required="tests"',
            'delivery.command="run"',
            'hooks.cleanup="run"',
            'workflow.stages=["A"]\nworkflow.stages=["B"]',
        ]:
            with self.subTest(fragment=fragment), self.assertRaises(ValueError):
                parse(PROJECT + fragment)
        for source in ["", "project.name=2", 'project.name=""', 'project.name="a\\nb"']:
            with self.subTest(source=source), self.assertRaises(ValueError):
                parse(BOARD + source)
        with self.assertRaises(ValueError):
            render({"name": "Injected\n[hooks]"}, SQLITE)
