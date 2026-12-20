"""Read a single issue through an authenticated provider CLI."""

import json
import os
import re
import subprocess
from datetime import datetime
from urllib.parse import quote


def validate_repository(provider: str, repository: str) -> None:
    """Accept repository paths only. Neither host nor CLI options come from a board."""
    if provider not in ("github", "gitlab"):
        raise ValueError("Issue source must be github or gitlab")
    parts = repository.split("/") if isinstance(repository, str) else []
    if len(parts) < 2 or (provider == "github" and len(parts) != 2):
        raise ValueError("Expected owner/repository or a GitLab group/project path")
    for part in parts:
        if not re.fullmatch(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*", part) or part in (
            ".",
            "..",
        ):
            raise ValueError("Invalid repository path component")


def _text(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or re.search(r"[\x00-\x1f\x7f-\x9f]", value)
    ):
        raise ValueError("Invalid issue text")
    return value


def read_issue(provider: str, repository: str, number: int) -> dict:  # ruff: ignore[C901, PLR0912] Existing complexity tracked in #62
    """Return display metadata only. A closed issue is not proof of delivery."""
    validate_repository(provider, repository)
    if type(number) is not int or number < 1:
        raise ValueError("Issue number must be a positive integer")
    github = provider == "github"
    if github:
        cli, host = "gh", "github.com"
        endpoint = f"repos/{repository}/issues/{number}"
    else:
        cli, host = "glab", "gitlab.com"
        endpoint = f"projects/{quote(repository, safe='')}/issues/{number}"

    # Avoid repository-local CLI configuration and never relay diagnostic output.
    try:
        result = subprocess.run(
            [cli, "api", "--hostname", host, "--method", "GET", endpoint],
            cwd=os.path.abspath(os.sep),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=True,
        )
    except FileNotFoundError:
        raise ValueError(f"Install {cli} to read issues from {host}") from None
    except subprocess.TimeoutExpired:
        raise ValueError(f"{cli} issue lookup timed out") from None
    except (OSError, subprocess.SubprocessError):
        raise ValueError(
            f"{cli} could not read this issue. Check access and authentication"
        ) from None

    try:
        issue = json.loads(result.stdout)
    except (ValueError, RecursionError):
        raise ValueError(f"{cli} did not return valid JSON") from None
    if not isinstance(issue, dict):
        raise ValueError(f"Expected a single {provider} issue")
    if github and "pull_request" in issue:
        raise ValueError("Pull requests cannot be used as issues")

    try:
        observed = issue["number" if github else "iid"]
        if type(observed) is not int or observed != number:
            raise ValueError
        url = _text(issue["html_url" if github else "web_url"])
        routes = ("issues",) if github else ("-/issues", "-/work_items")
        valid_urls = {
            f"https://{host}/{repository.lower()}/{route}/{number}" for route in routes
        }
        if not url.isascii() or url.lower() not in valid_urls:
            raise ValueError
        labels = issue["labels"]
        if not isinstance(labels, list):
            raise ValueError
        names = sorted(_text(label["name"] if github else label) for label in labels)
        states = {"open" if github else "opened": "open", "closed": "closed"}
        state = states[issue["state"]]
        updated = _text(issue["updated_at"])
        if datetime.fromisoformat(updated).tzinfo is None:
            raise ValueError
        title = _text(issue["title"])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"Invalid or mismatched {provider} issue") from None

    return {
        "provider": provider,
        "repository": repository,
        "number": number,
        "title": title,
        "url": url,
        "state": state,
        "updated_at": updated,
        "labels": names,
    }
