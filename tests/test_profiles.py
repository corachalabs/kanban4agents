import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts"))

from profiles import PROFILES, parse, render


class ProfileTests(unittest.TestCase):
    def test_minimal_defaults_are_independent(self):
        source = '[project]\nname = "Atlas"'
        config = parse(source)
        self.assertEqual(config, {
            "name": "Atlas", "profile": "minimal", "provider": "local", "repository": "",
            "stages": ["Backlog", "Ready", "Doing"], "priorities": ["P0", "P1", "P2", "P3"],
            "required": [],
        })
        config["stages"].pop()
        config["required"].append("tests")
        self.assertEqual(parse(source)["stages"][-1], "Doing")
        self.assertEqual(parse(source)["required"], [])

    def test_round_trip_profiles_and_quoted_project_names(self):
        name = 'R&D "Ångström" 🛰'
        self.assertEqual(set(PROFILES), {"minimal", "software", "open-source", "production"})
        for key in PROFILES:
            with self.subTest(key=key):
                source = render(name, key)
                self.assertNotIn("repository", source)
                config = parse(source)
                self.assertEqual(config["name"], name)
                self.assertEqual(config["profile"], key)
                self.assertEqual(config["stages"], PROFILES[key]["stages"])
                self.assertEqual(config["required"], PROFILES[key]["required"])
        self.assertEqual(parse(render(name, "software"))["required"], ["tests", "review"])
        self.assertIn("cleanup", parse(render(name, "production"))["required"])

    def test_custom_labels_and_order(self):
        config = parse("""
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
        config = parse('project.name="Atlas"\nproject.profile="software"\nworkflow.stages=["Draft"]')
        self.assertEqual(config["stages"], ["Draft"])
        self.assertEqual(config["required"], ["tests", "review"])

    def test_provider_repositories(self):
        for provider, repo in [("github", "org/name"), ("gitlab", "org/sub/name")]:
            with self.subTest(provider=provider):
                config = parse(render("Atlas", "open-source", provider, repo))
                self.assertEqual((config["provider"], config["repository"]), (provider, repo))
                for bad in ["", "-o/config", "org/../name", "https://example.org/org/name"]:
                    with self.assertRaises(ValueError):
                        render("Atlas", "software", provider, bad)

    def test_invalid_or_ambiguous_values(self):
        for fragment in [
            'project.profile="custom"', 'project.profile="custom"\nworkflow.stages=["A"]',
            'project.profile="custom"\ndelivery.required=[]', 'project.profile="unknown"',
            'project.profile=[]', 'project.name="Twice"', 'project.provider="GitHub"',
            'project.repository="org/name"', 'project.token="secret"', 'project.provider=false',
            'workflow="Ready"', 'workflow.priorities=[]', 'workflow.stages=[]',
            'workflow.stages=["doing","Doing"]', 'workflow.stages=["DELIVERED"]',
            'workflow.stages=["Ｄelivered"]', 'workflow.priorities=["P0","p0"]',
            'workflow.stages=["--apply"]', 'workflow.stages=["Ready ","Ready"]',
            'delivery.required=["test","TEST"]', 'delivery.required=[""]',
            'delivery.required=[1]', 'delivery.required="tests"', 'delivery.command="run"',
            'hooks.cleanup="run"', 'workflow.stages=["A"]\nworkflow.stages=["B"]',
        ]:
            with self.subTest(fragment=fragment), self.assertRaises(ValueError):
                parse('project.name="Atlas"\n' + fragment)
        for source in ["", 'project.name=2', 'project.name=""', 'project.name="a\\nb"']:
            with self.subTest(source=source), self.assertRaises(ValueError):
                parse(source)
        with self.assertRaises(ValueError):
            render("Injected\n[hooks]")
