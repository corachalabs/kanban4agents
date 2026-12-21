"""Dispatch board operations and commit local changes to the SQLite event log."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from . import classification, profiles, sources, staleness, workflow

lazy from . import authority


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(*values):
    return hashlib.sha256(encode(values).encode()).hexdigest()


def initialize(root, path, request, token):
    if "backend" not in request:
        raise ValueError("Choose --backend sqlite, github or gitlab")
    selection = {"backend": request.pop("backend")}
    if "board_repository" in request:
        selection["repository"] = request.pop("board_repository")
    if "board_id" in request:
        selection["board_id"] = request.pop("board_id")
    staleness = request.pop("staleness", "observe")
    contents = profiles.render(request, selection, staleness=staleness)
    plan = digest(str(root), "init", contents)
    result = {"config": contents, "path": str(path), "token": plan}
    if token and token != plan:
        raise ValueError("Invalid init token. Preview again")
    if path.exists():
        if token and contents == path.read_text(encoding="utf-8"):
            return dict(result, applied=True, replayed=True)
        raise ValueError("Configuration already exists")
    if token:
        with path.open("x", encoding="utf-8") as file:
            file.write(contents)
    return dict(result, applied=bool(token))


_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  seq INTEGER PRIMARY KEY,
  token TEXT NOT NULL UNIQUE,
  board TEXT NOT NULL,
  recorded TEXT NOT NULL,
  request TEXT NOT NULL,
  number INTEGER NOT NULL,
  snapshot TEXT NOT NULL
)
"""


def board_pin(config):
    # Keep the original project settings fixed. Routes only affect future cards.
    # A versioned pin prevents an old client from applying project-wide rules to
    # routed cards even if the routing table is later removed from the TOML.
    return digest("card-policies-v1", project_settings(config))


def project_settings(config):
    # Storage selection and observation policy are separate from the pinned workflow.
    return {
        k: v
        for k, v in config.items()
        if k
        not in ("board", "profiles", "routing", "classification", "types", "staleness")
    }


def load(db, config):
    # A crash between creating the file and committing the first event can
    # leave an empty SQLite database. Do not repair it during a preview.
    if not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
        return {}, None
    last = db.execute(
        "SELECT token, board FROM events ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    if not last:
        return {}, None
    if last["board"] not in (board_pin(config), digest(project_settings(config))):
        raise ValueError(
            "Configuration differs from the original board. Restore its settings"
        )
    rows = db.execute("""
        SELECT snapshot FROM events
        WHERE seq IN (SELECT MAX(seq) FROM events GROUP BY number)
    """)
    cards = [json.loads(row[0]) for row in rows]
    for card in cards:
        # Older snapshots predate per-card rules. Never route them through a new default.
        if "profile" not in card:
            card.update(profiles.project_policy(config))
    return {c["id"]: c for c in cards}, last["token"]


def read(db, cards, config, request):
    op = request["op"]
    if op == "profiles":
        if "card" in request:
            card = workflow.lookup(cards, request["card"])
            return {
                "id": card["id"],
                "profile": card["profile"],
                "stage": card["stage"],
                "owner": card["owner"],
                "staleness": staleness.for_card(config, card),
            }
        return classification.describe(config)
    if op == "show":
        card = workflow.lookup(cards, request["id"])
        rows = db.execute(
            "SELECT seq, recorded, request, token, snapshot FROM events WHERE number=? ORDER BY seq",
            (card["id"],),
        )
        history = []
        for row in rows:
            event = dict(row, request=json.loads(row["request"]))
            snapshot = event.pop("snapshot")
            if event["request"]["op"] == "create":
                decision = json.loads(snapshot).get("classification")
                if decision:
                    event["classification"] = decision
            history.append(event)
        return {"card": workflow.view(card, cards), "history": history}
    items = [
        workflow.view(c, cards)
        for c in workflow.ordered(cards, config)
        if not c["outcome"] or request.get("all")
    ]
    if op == "next":
        available = (
            c
            for c in items
            if not c["owner"] and not c["blocker"] and not c["waiting_for"]
        )
        return {"card": next(available, None)}
    return {"project": config, "cards": items}


def _validate_request(request: dict, token: str | None) -> None:
    if token is not None and not token:
        raise ValueError("An apply token cannot be empty")
    if "confirmed_by" in request and (request["op"] != "create" or not token):
        raise ValueError("Use --confirmed-by only when applying a creation preview")


def _check_local_path(database):
    if database.parent.is_symlink() or database.is_symlink():
        raise ValueError("Refusing symlinked configuration or board")


def run(root, request, token=None):
    """Resolve the selected authority before any local preview, replay or write."""
    root = root.resolve(strict=True)
    path = root / ".kanban4agents.toml"
    if path.is_symlink():
        raise ValueError("Refusing symlinked configuration or board")
    if not root.is_dir():
        raise ValueError("Choose a project directory")
    _validate_request(request, token)
    database = root / ".kanban4agents" / "board.sqlite3"
    op = request["op"]
    if op == "init":
        _check_local_path(database)
        return initialize(
            root, path, {k: v for k, v in request.items() if k != "op"}, token
        )
    if not path.is_file():
        raise ValueError(
            "No .kanban4agents.toml in this project. Check --root or run init"
        )
    config = profiles.parse(path.read_text(encoding="utf-8"))
    if op == "issue":
        return sources.read_issue(
            config["provider"], config["repository"], request["id"]
        )
    backend = config["board"]["backend"]
    if backend == "sqlite":
        _check_local_path(database)
    if op == "capabilities":
        return authority.capabilities(authority.identity(root, config), database)
    if backend != "sqlite":
        if op == "profiles" and "card" not in request:
            return classification.describe(config)
        raise ValueError(f"{backend} board operations are unsupported by this client")

    return _run_local(database, config, request, token)


def _database_exists(database):
    # Path.exists() also hides permission errors. Only a missing file is empty.
    try:
        database.stat()
    except FileNotFoundError:
        return False
    return True


def _source(database, config, proposal, token, confirmer):
    folder = database.parent
    root = folder.parent
    exists = _database_exists(database)
    if token and not exists:
        # A bad first token should not create a directory, journal or empty database.
        first_card = workflow.transition({}, config, proposal)
        if digest(str(root), config, None, proposal, first_card) != token:
            raise ValueError("Stale or mismatched preview. Preview again")
        classification.confirm(first_card, confirmer)
    if token:
        folder.mkdir(mode=0o700, exist_ok=True)
        ignore = folder / ".gitignore"
        if ignore.is_symlink():
            raise ValueError("Refusing symlinked board ignore file")
        try:
            with ignore.open("x", encoding="utf-8") as file:
                file.write("*\n")
        except FileExistsError:
            pass
        return database.as_uri() + "?mode=rwc"
    return database.as_uri() + "?mode=ro" if exists else ":memory:"


def _replay(db, token, request, cards):
    previous = db.execute("SELECT * FROM events WHERE token=?", (token,)).fetchone()
    if not previous:
        return None
    if json.loads(previous["request"]) != request:
        raise ValueError("Token belongs to a different request")
    return {
        "applied": True,
        "replayed": True,
        "token": token,
        "original_snapshot": json.loads(previous["snapshot"]),
        "card": workflow.view(cards[previous["number"]], cards),
    }


def _run_local(database, config, request, token):
    """Validate a preview again under the write lock, then commit exactly once."""
    root = database.parent.parent
    path = root / ".kanban4agents.toml"
    op = request["op"]
    # A confirmation is a receipt, never input to classification.
    proposal = request.copy()
    confirmer = None
    if "confirmed_by" in proposal:
        confirmer = workflow.identity(proposal.pop("confirmed_by"))
    source = _source(database, config, proposal, token, confirmer)

    with closing(sqlite3.connect(source, uri=True, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if token else "BEGIN")
        if token or source == ":memory:":
            db.execute(_SCHEMA)
        cards, head = load(db, config)
        if op in ("board", "next", "show", "profiles"):
            return read(db, cards, config, request)
        if token and (previous := _replay(db, token, request, cards)):
            return previous

        card = workflow.transition(cards, config, proposal)
        plan = digest(str(root), config, head, proposal, card)
        cards[card["id"]] = card
        if not token:
            result = {
                "applied": False,
                "token": plan,
                "card": workflow.view(card, cards),
            }
            if op == "create" and "classification" in card:
                result["confirmation_required"] = classification.needs_confirmation(
                    card
                )
            return result
        if plan != token or profiles.parse(path.read_text(encoding="utf-8")) != config:
            raise ValueError("Stale or mismatched preview. Preview again")
        if op == "create":
            classification.confirm(card, confirmer)
        db.execute(
            """
            INSERT INTO events (token, board, recorded, request, number, snapshot)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            (
                plan,
                board_pin(config),
                datetime.now(timezone.utc).isoformat(),
                encode(request),
                card["id"],
                encode(card),
            ),
        )
        stored = db.execute(
            "SELECT snapshot FROM events WHERE token=?", (token,)
        ).fetchone()
        if not stored or json.loads(stored[0]) != card:
            raise ValueError("Stored card did not match the preview")
        return {"applied": True, "token": plan, "card": workflow.view(card, cards)}
