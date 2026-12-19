import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/kanban4agents/scripts")
)
from kanban4agents.sources import read_issue, validate_repository

GITHUB = {
    "number": 17,
    "html_url": "https://github.com/Team/example/issues/17",
    "title": "Fix café search",
    "updated_at": "2026-03-05T17:01:00Z",
    "state": "open",
    "labels": [{"name": "search"}, {"name": "bug"}],
    "body": "Private discussion",
}


@patch("kanban4agents.sources.subprocess.run")
class TestSources(unittest.TestCase):
    def test_github_reads_selected_metadata_only(self, run):
        run.return_value.stdout = json.dumps(GITHUB).encode()
        result = read_issue("github", "team/example", 17)
        self.assertEqual(
            result,
            {
                "provider": "github",
                "repository": "team/example",
                "number": 17,
                "title": "Fix café search",
                "url": GITHUB["html_url"],
                "state": "open",
                "updated_at": GITHUB["updated_at"],
                "labels": ["bug", "search"],
            },
        )
        run.assert_called_once()
        self.assertEqual(
            run.call_args.args[0],
            [
                "gh",
                "api",
                "--hostname",
                "github.com",
                "--method",
                "GET",
                "repos/team/example/issues/17",
            ],
        )
        self.assertNotIn("shell", run.call_args.kwargs)
        self.assertTrue(run.call_args.kwargs["check"])
        self.assertIs(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_gitlab_uses_project_iid_and_encodes_group(self, run):
        for route, status, expected in (
            ("issues", "opened", "open"),
            ("work_items", "closed", "closed"),
        ):
            url = f"https://gitlab.com/group/sub/team-x/-/{route}/2"
            run.return_value.stdout = json.dumps(
                {
                    "id": 372,
                    "iid": 2,
                    "web_url": url,
                    "title": "Check release",
                    "updated_at": "2026-02-20T15:00:00.002+00:00",
                    "state": status,
                    "labels": ["tests", "build"],
                    "description": "Hidden",
                }
            ).encode()
            issue = read_issue("gitlab", "group/sub/team-x", 2)
            self.assertEqual(issue["url"], url)
            self.assertEqual(issue["state"], expected)
            self.assertEqual(issue["number"], 2)
            self.assertEqual(issue["labels"], ["build", "tests"])
            self.assertNotIn("description", issue)
            self.assertEqual(
                run.call_args.args[0],
                [
                    "glab",
                    "api",
                    "--hostname",
                    "gitlab.com",
                    "--method",
                    "GET",
                    "projects/group%2Fsub%2Fteam-x/issues/2",
                ],
            )

    def test_invalid_inputs_never_run_a_command(self, run):
        validate_repository("github", "team/.github")
        for provider, repo in [
            ("other", "team/repo"),
            ("github", "a/b/c"),
            ("gitlab", "group"),
            ("gitlab", "a/../b"),
            ("github", "a/."),
            ("gitlab", "a//b"),
            ("gitlab", "a/%2F"),
            ("github", "a/{repo}"),
            ("gitlab", "a/:id"),
            ("github", "x/y?debug"),
            ("github", "x/y;echo"),
            ("github", "x/y\n"),
            ("gitlab", "https://untrusted.invalid/g/p"),
            ("gitlab", None),
        ]:
            with self.subTest(repo=repo), self.assertRaises(ValueError):
                read_issue(provider, repo, 1)
        for number in [0, -1, True, 1.2, "3", "1/labels", None]:
            with self.subTest(number=number), self.assertRaises(ValueError):
                read_issue("github", "a/b", number)
        run.assert_not_called()

    def test_mismatched_target_and_malformed_issues(self, run):
        for invalid in [
            {"pull_request": {}},
            {"number": 18},
            {"number": 17.0},
            {"html_url": "https://github.com/team/other/issues/17"},
            {"html_url": "https://example.org/team/example/issues/17"},
            {"html_url": "https://github.com/team/example/issues/18"},
            {"labels": ["bug"]},
            {"labels": {}},
            {"labels": [{"name": None}]},
            {"state": "pending"},
            {"updated_at": "yesterday"},
            {"title": "\x1b[31m"},
        ]:
            run.return_value.stdout = json.dumps(GITHUB | invalid).encode()
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                read_issue("github", "team/example", 17)
        for payload in [b"{}", b"[]", b"unparseable", b"\xff"]:
            run.return_value.stdout = payload
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                read_issue("github", "team/example", 17)

    def test_cli_failures_are_redacted_and_not_retried(self, run):
        run.side_effect = [
            FileNotFoundError("sensitive"),
            subprocess.TimeoutExpired("sensitive", 30),
            subprocess.CalledProcessError(1, "sensitive", stderr=b"sensitive"),
        ]
        for _ in range(3):
            with self.assertRaises(ValueError) as error:
                read_issue("github", "team/example", 17)
            self.assertNotIn("sensitive", str(error.exception))
        self.assertEqual(run.call_count, 3)
