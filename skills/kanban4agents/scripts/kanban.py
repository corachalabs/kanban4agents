#!/usr/bin/env python3
"""Preview changes to a project board, then apply the exact reviewed request."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

import board
from profiles import PROFILES


def parser():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", type=Path, default=Path.cwd(), help="Project directory (default: cwd)")
    commands = cli.add_subparsers(dest="op", required=True)

    def command(name, help_text, *, card=False, write=False):
        cmd = commands.add_parser(name, help=help_text, description=help_text,
                                  allow_abbrev=False, argument_default=argparse.SUPPRESS)
        if card:
            cmd.add_argument("id", type=int)
        if write:
            if name != "init":
                cmd.add_argument("--actor", required=True, help="human:NAME, ai:NAME or bot:NAME")
            cmd.add_argument("--apply", metavar="TOKEN", help="Apply a previously previewed change")
        return cmd

    init = command("init", "Prepare a project configuration", write=True)
    init.add_argument("--name", required=True)
    init.add_argument("--profile", choices=PROFILES, default="minimal")
    init.add_argument("--provider", choices=("local", "github", "gitlab"), default="local")
    init.add_argument("--repository", help="Owner/repo, or a GitLab project path")
    command("board", "List cards in priority order").add_argument("--all", action="store_true")
    command("profiles", "List the default and each configured card type with its effective rules")
    command("show", "Read one card and its history", card=True)
    command("next", "Suggest the highest-priority unowned card without blockers")
    command("issue", "Read one external issue by provider number", card=True)
    new = command("create", "Propose a new card", write=True)
    new.add_argument("title")
    new.add_argument("--type", action="append", help="One card type. Omit for the default profile")
    new.add_argument("--accept", action="append", required=True, help="One criterion, repeatable")
    new.add_argument("--next", required=True)
    new.add_argument("--issue", type=int, help="Link a provider issue number without fetching it")
    plan = command("plan", "Revise priority, next action or dependencies", card=True, write=True)
    plan.add_argument("--next")
    for cmd in (new, plan):
        cmd.add_argument("--priority")
        cmd.add_argument("--depends-on", type=int, nargs="+", help="Full list of prerequisite card IDs")
    plan.add_argument("--clear-dependencies", action="store_true")
    command("claim", "Take ownership of an available card", card=True, write=True)
    move = command("move", "Advance one stage or return to an earlier one", card=True, write=True)
    move.add_argument("stage")
    move.add_argument("--next")
    handoff = command("handoff", "Transfer ownership with a next action", card=True, write=True)
    handoff.add_argument("--to", required=True)
    handoff.add_argument("--next", required=True)
    block = command("block", "Record an obstacle without losing the stage", card=True, write=True)
    block.add_argument("--reason", required=True)
    block.add_argument("--until", required=True)
    clear = command("unblock", "Resolve an explicit obstacle", card=True, write=True)
    clear.add_argument("--reason", required=True)
    proof = command("prove", "Record evidence for one criterion or gate", card=True, write=True)
    proof.add_argument("key", help="A1, A2, gate:tests, ...")
    proof.add_argument("proof", help="Verifiable result and reference")
    command("deliver", "Check completion and record Delivered", card=True, write=True)
    return cli


def main():
    args = vars(parser().parse_args())
    try:
        if "type" in args:
            if len(args["type"]) != 1:
                raise ValueError("Specify --type only once")
            args["type"] = args["type"][0]
        if args.pop("clear_dependencies", False):
            if "depends_on" in args:
                raise ValueError("Choose either --clear-dependencies or --depends-on")
            args["depends_on"] = []
        root = args.pop("root")
        token = args.pop("apply", None)
        result = board.run(root, args, token)
    except (ValueError, OSError, sqlite3.Error, OverflowError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
