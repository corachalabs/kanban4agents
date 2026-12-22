"""Preview changes to a project board, then apply the exact reviewed request."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from . import checks, staleness
from .profiles import PROFILES

lazy from . import board, viewer


class Once(argparse.Action):
    """Prevent a later flag from silently replacing a classification decision."""

    def __call__(self, parser, namespace, values, option_string=None):
        if hasattr(namespace, self.dest):
            raise ValueError(f"Specify {option_string} only once")
        setattr(namespace, self.dest, values)


def _add_command(commands, name, help_text, *, card=False) -> argparse.ArgumentParser:
    cmd = commands.add_parser(
        name,
        help=help_text,
        description=help_text,
        allow_abbrev=False,
        argument_default=argparse.SUPPRESS,
    )
    if card:
        cmd.add_argument("id", type=int)
    return cmd


def _add_change_options(cmd: argparse.ArgumentParser, *, require_actor=True) -> None:
    if require_actor:
        cmd.add_argument(
            "--actor",
            required=True,
            action=Once,
            help="human:NAME, ai:NAME or bot:NAME",
        )
    cmd.add_argument(
        "--apply",
        metavar="TOKEN",
        action=Once,
        help="Apply a previously previewed change",
    )


def _add_card_change(commands, name, help_text) -> argparse.ArgumentParser:
    cmd = _add_command(commands, name, help_text, card=True)
    _add_change_options(cmd)
    return cmd


def _add_init_command(commands) -> None:
    init = _add_command(commands, "init", "Prepare a project configuration")
    _add_change_options(init, require_actor=False)
    init.add_argument("--name", required=True)
    init.add_argument("--profile", choices=PROFILES, default="minimal")
    init.add_argument(
        "--provider", choices=("local", "github", "gitlab"), default="local"
    )
    init.add_argument("--repository", help="Owner/repo, or a GitLab project path")
    init.add_argument(
        "--staleness",
        choices=staleness.MODES,
        action=Once,
        help="Observe by default. Choose off for an alpha.3-compatible configuration",
    )


def _add_read_commands(commands) -> None:
    listing = _add_command(commands, "board", "List cards in priority order")
    listing.add_argument("--all", action="store_true")
    view = _add_command(
        commands, "view", "Browse cards in the terminal or print a plain snapshot"
    )
    # Older argparse versions try to parse SUPPRESS as an integer here.
    view.add_argument("id", type=int, nargs="?", default=None, help="Open a local card")
    view.add_argument("--all", action="store_true", help="Include delivered cards")
    policies = _add_command(
        commands,
        "profiles",
        "List the default and each configured card type with its effective rules",
    )
    policies.add_argument(
        "--card",
        type=int,
        action=Once,
        metavar="ID",
        help="Inspect the effective staleness policy for an existing card",
    )
    _add_command(commands, "show", "Read one card and its history", card=True)
    _add_command(
        commands, "next", "Suggest the highest-priority unowned card without blockers"
    )
    _add_command(
        commands, "issue", "Read one external issue by provider number", card=True
    )


def _add_planning_commands(commands) -> None:
    new = _add_command(commands, "create", "Propose a new card")
    _add_change_options(new)
    new.add_argument("title")
    new.add_argument(
        "--type", action=Once, help="Declared type for explicit or legacy routing"
    )
    new.add_argument(
        "--suggest",
        action=Once,
        metavar="TYPE",
        help="Propose a type in assisted or automatic mode",
    )
    new.add_argument(
        "--ambiguous",
        action="store_true",
        help="Flag uncertain scope and use the safe fallback",
    )
    new.add_argument(
        "--reason", action=Once, help="Concise justification for this classification"
    )
    new.add_argument(
        "--override-type", action=Once, help="Propose a human-approved change of type"
    )
    new.add_argument(
        "--override-reason", action=Once, help="Reason for changing the proposed type"
    )
    new.add_argument(
        "--confirmed-by",
        action=Once,
        help="Human approving this exact preview, at apply time",
    )
    new.add_argument(
        "--accept", action="append", required=True, help="One criterion, repeatable"
    )
    new.add_argument("--next", required=True)
    new.add_argument(
        "--issue", type=int, help="Link a provider issue number without fetching it"
    )
    plan = _add_card_change(
        commands, "plan", "Revise priority, next action or dependencies"
    )
    plan.add_argument("--next")
    for cmd in (new, plan):
        cmd.add_argument("--priority")
        cmd.add_argument(
            "--depends-on",
            type=int,
            nargs="+",
            help="Full list of prerequisite card IDs",
        )
    plan.add_argument("--clear-dependencies", action="store_true")


def _add_check_commands(commands) -> None:
    target = _add_card_change(commands, "target", "Set the revision to verify")
    check = _add_card_change(
        commands, "check", "Record a reported check result without running a command"
    )
    check.add_argument("key", help="A required revision check, such as gate:tests")
    for cmd in (target, check):
        cmd.add_argument(
            "--source", required=True, action=Once, help="Stable source ID"
        )
        cmd.add_argument(
            "--revision", required=True, action=Once, help="Exact revision or unknown"
        )
    check.add_argument(
        "--command",
        required=True,
        action=Once,
        help="Executable name without arguments",
    )
    check.add_argument(
        "--at",
        required=True,
        action=Once,
        help="UTC check time, e.g. 2026-01-02T03:04:05Z",
    )
    check.add_argument("--result", required=True, action=Once, choices=checks.RESULTS)
    check.add_argument("--link", action=Once, help="HTTPS run or artifact link")


def _add_workflow_commands(commands) -> None:
    _add_card_change(commands, "claim", "Take ownership of an available card")
    move = _add_card_change(
        commands, "move", "Advance one stage or return to an earlier one"
    )
    move.add_argument("stage")
    move.add_argument("--next")
    handoff = _add_card_change(
        commands, "handoff", "Transfer ownership with a next action"
    )
    handoff.add_argument("--to", required=True)
    handoff.add_argument("--next", required=True)
    block = _add_card_change(
        commands, "block", "Record an obstacle without losing the stage"
    )
    block.add_argument("--reason", required=True)
    block.add_argument("--until", required=True)
    clear = _add_card_change(commands, "unblock", "Resolve an explicit obstacle")
    clear.add_argument("--reason", required=True)
    proof = _add_card_change(
        commands, "prove", "Record evidence for one criterion or gate"
    )
    proof.add_argument("key", help="A1, A2, gate:tests, ...")
    proof.add_argument("proof", help="Verifiable result and reference")
    _add_check_commands(commands)
    _add_card_change(commands, "deliver", "Check completion and record Delivered")


def parser() -> argparse.ArgumentParser:
    """Build the CLI with commands in help display order."""
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument(
        "--root", type=Path, default=Path.cwd(), help="Project directory (default: cwd)"
    )
    commands = cli.add_subparsers(dest="op", required=True)
    _add_init_command(commands)
    _add_read_commands(commands)
    _add_planning_commands(commands)
    _add_workflow_commands(commands)
    return cli


def main():
    try:
        args = vars(parser().parse_args())
        if args.pop("clear_dependencies", False):
            if "depends_on" in args:
                raise ValueError("Choose either --clear-dependencies or --depends-on")
            args["depends_on"] = []
        root = args.pop("root")
        if args["op"] == "view":
            return viewer.view(root, args.get("id"), include_all=args.get("all", False))
        token = args.pop("apply", None)
        result = board.run(root, args, token)
    except (ValueError, OSError, sqlite3.Error, OverflowError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0
