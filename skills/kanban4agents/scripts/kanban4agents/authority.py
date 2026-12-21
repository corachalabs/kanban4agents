"""Resolve a board independently of issue lookups and session connectors."""

import hashlib
import os
import re
import stat
from pathlib import Path
from typing import TypedDict

from .sources import validate_repository

_HOSTS = {"github": "github.com", "gitlab": "gitlab.com"}
_OPERATIONS = ("read", "write", "assignment", "dependency", "history", "concurrency")


class BoardIdentity(TypedDict):
    """The board and repository scope for a single source of truth."""

    backend: str
    host: str
    repository: str | None
    board_id: str | int


def _positive_number(value: object) -> bool:
    return type(value) is int and value > 0


def _github_id(value: object, prefix: str) -> bool:
    return isinstance(value, str) and bool(
        re.fullmatch(prefix + r"[a-zA-Z0-9_-]+", value)
    )


def settings(table: object) -> dict:
    """Require one explicit authority before any board or issue access."""
    if table is None:
        raise ValueError(
            "Missing [board]. Restore the board settings. For an existing SQLite "
            'board only, add [board] with backend = "sqlite".'
        )
    if table == {"backend": "sqlite"}:
        return table.copy()
    if not isinstance(table, dict) or table.keys() != {
        "backend",
        "repository",
        "board_id",
    }:
        raise ValueError(
            "Use [board] backend = 'sqlite' alone or specify a remote backend, "
            "repository and board_id (init requires --board-repository and --board-id)"
        )
    backend = table["backend"]
    if backend not in ("github", "gitlab"):
        raise ValueError("Unsupported board.backend")
    repository = table["repository"]
    validate_repository(backend, repository)
    board_id = table["board_id"]
    if backend == "github" and not _github_id(board_id, "PVT_"):
        raise ValueError("Expected a GitHub Project node ID for board.board_id")
    if backend == "gitlab" and not _positive_number(board_id):
        raise ValueError("Expected a positive GitLab board ID for board.board_id")
    return {**table, "repository": repository.lower()}


def identity(root: Path, config: dict) -> BoardIdentity:
    """Return a stable key within this host without exposing the local root."""
    selection = config["board"]
    if selection["backend"] != "sqlite":
        return BoardIdentity(host=_HOSTS[selection["backend"]], **selection)
    return BoardIdentity(
        backend="sqlite",
        host="local",
        repository=None,
        board_id=hashlib.sha256(os.fsencode(root.resolve(strict=True))).hexdigest(),
    )


def card_reference(
    board: BoardIdentity, number: int, *, item_id: str | None = None
) -> dict:
    """Scope a local card or remote issue, retaining GitHub membership separately."""
    if not _positive_number(number):
        raise ValueError("Expected a positive card or issue number")
    if item_id is not None and (
        board["backend"] != "github" or not _github_id(item_id, "PVTI_")
    ):
        raise ValueError("Only a GitHub Project item can have an item_id")
    if board["backend"] == "sqlite":
        return {"board": board, "card_id": number}
    issue = {"host": board["host"], "repository": board["repository"], "number": number}
    return {"board": board, "issue": issue, "item_id": item_id}


def _allowed(path: Path, mode: int) -> bool:
    return os.access(path, mode, effective_ids=os.access in os.supports_effective_ids)


def _local_access(database: Path) -> tuple[str, str]:
    """Estimate filesystem access without opening SQLite or creating files."""
    folder = database.parent
    try:
        try:
            mode = database.stat().st_mode
        except FileNotFoundError:
            parent = folder if folder.exists() else folder.parent
            writable = _allowed(parent, os.W_OK | os.X_OK)
        else:
            if not stat.S_ISREG(mode):
                return "unavailable", "unavailable"
            if not _allowed(database, os.R_OK):
                return "denied", "denied"
            writable = _allowed(database, os.W_OK) and _allowed(
                folder, os.W_OK | os.X_OK
            )
    except PermissionError:
        return "denied", "denied"
    except NotADirectoryError:
        return "unavailable", "unavailable"
    except OSError:
        return "unknown", "unknown"
    if (folder / ".gitignore").is_symlink():
        return "available", "unavailable"
    return "available", "available" if writable else "denied"


def capabilities(board: BoardIdentity, database: Path) -> dict:
    """Describe this invocation's support. Never infer remote access from a login."""
    if board["backend"] != "sqlite":
        return {
            "board": board,
            "principal": None,
            "operations": dict.fromkeys(_OPERATIONS, "unsupported"),
            "reason": "Remote board adapter not implemented. Permissions are unknown.",
        }
    read, write = _local_access(database)
    return {
        "board": board,
        "principal": f"uid:{os.geteuid()}"
        if hasattr(os, "geteuid")
        else "current-process",
        "operations": {
            "read": read,
            "write": write,
            "assignment": write,
            "dependency": write,
            "history": read,
            "concurrency": write,
        },
        "reason": "Local filesystem access. SQLite serializes cooperating writers.",
    }
