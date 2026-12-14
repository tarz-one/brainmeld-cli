#!/usr/bin/env python3
"""A local two-party review ledger. Python 3.9+, standard library only."""
import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys
from contextlib import closing

VERDICTS = ("ACKNOWLEDGED", "CONCERN", "CONTRADICTION", "NEEDS_CONTEXT")
PENDING = "PEER_SYNC_PENDING"
CHALLENGE = "AWAITING_EXECUTOR_RESPONSE"
APP_ID = 0x424D4C44  # BMLD in the SQLite header
SCHEMA = f"""
PRAGMA application_id = {APP_ID};
PRAGMA user_version = 1;
CREATE TABLE runs (
    project TEXT, name TEXT, author TEXT NOT NULL, peer TEXT NOT NULL,
    intent TEXT NOT NULL, status TEXT NOT NULL, revision INTEGER NOT NULL,
    PRIMARY KEY(project, name)
);
CREATE TABLE events (
    project TEXT, name TEXT, seq INTEGER, actor TEXT, kind TEXT, message TEXT,
    evidence TEXT, status TEXT, revision INTEGER,
    PRIMARY KEY(project, name, seq),
    FOREIGN KEY(project, name) REFERENCES runs(project, name)
);
"""


def label(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", value):
        raise ValueError("Use a lowercase label (1–48 letters, digits, _ or -).")
    return value


def note(value):
    value = value.strip()
    if not value or len(value) > 4000 or not value.isprintable():
        raise ValueError("Supply 1–4000 printable characters on one line.")
    return value


class Ledger:
    """All lookups use the pair (project, name). Role strings are assertions of trust."""

    def __init__(self, db, *, create=False):
        self.db = db
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        if create:
            db.executescript(SCHEMA)
        if (db.execute("PRAGMA application_id").fetchone()[0] != APP_ID or
                db.execute("PRAGMA user_version").fetchone()[0] != 1):
            raise ValueError("Unsupported ledger format.")

    def post(self, project, name, actor, kind, message, *, peer=None,
             evidence=None, revision=None):
        key = (label(project), label(name))
        actor, message = label(actor), note(message)
        if kind == "intent":
            if not peer or label(peer) == actor:
                raise ValueError("Choose a distinct peer.")
        if kind in ("checkpoint", "revise"):
            evidence = note(evidence or "")

        # Serialize the read, state check, transition and event in one transaction.
        with self.db as db:
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT * FROM runs WHERE project=? AND name=?", key).fetchone()
            if kind == "intent":
                if run:
                    raise ValueError("Run already exists in this project.")
                status, version = "ACTIVE", 0
                db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?)",
                           (*key, actor, peer, message, status, version))
            else:
                if not run:
                    raise ValueError("Unknown run in this project.")
                version = run["revision"]
                if kind in ("checkpoint", "revise"):
                    expected = "ACTIVE" if kind == "checkpoint" else CHALLENGE
                    if actor != run["author"] or run["status"] != expected:
                        raise ValueError(f"Only the author can {kind} from {expected}.")
                    version += 1
                    status = PENDING
                elif kind in VERDICTS:
                    if actor != run["peer"] or run["status"] != PENDING:
                        raise ValueError("Only the named peer can review a pending checkpoint.")
                    if revision != version:
                        raise ValueError(f"Stale receipt. Inspect revision {version} before reviewing.")
                    status = "COMPLETE" if kind == "ACKNOWLEDGED" else CHALLENGE
                else:
                    raise ValueError("Unknown event.")
                db.execute("UPDATE runs SET status=?, revision=? WHERE project=? AND name=?",
                           (status, version, *key))
            seq = db.execute("SELECT COUNT(*)+1 FROM events WHERE project=? AND name=?", key).fetchone()[0]
            db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)",
                       (*key, seq, actor, kind, message, evidence, status, version))
        return {"project": project, "name": name, "status": status, "revision": version}

    def board(self, project, limit=5, pending=False):
        if not 1 <= limit <= 25:
            raise ValueError("Limit must be between 1 and 25.")
        label(project)
        where = " WHERE project=?" + (" AND status=?" if pending else "")
        args = (project, PENDING) if pending else (project,)
        with self.db as db:
            db.execute("BEGIN")
            total = db.execute("SELECT COUNT(*) FROM runs" + where, args).fetchone()[0]
            queue = db.execute("SELECT COUNT(*) FROM runs WHERE project=? AND status=?",
                               (project, PENDING)).fetchone()[0]
            rows = db.execute("SELECT name,author,peer,status,revision,substr(intent,1,96) AS intent,"
                              "length(intent)>96 AS clipped FROM runs" + where +
                              " ORDER BY rowid DESC LIMIT ?", (*args, limit))
            items = [dict(r) for r in rows]
        return {"project": project, "pending_receipts": queue, "runs": items,
                "page": {"total": total, "returned": len(items), "has_more": total > len(items)}}

    def show(self, project, name):
        key = (label(project), label(name))
        rows = self.db.execute("SELECT seq,actor,kind,message,evidence,status,revision FROM events"
                               " WHERE project=? AND name=? ORDER BY seq", key)
        events = [dict(r) for r in rows]
        if not events:
            raise ValueError("Unknown run in this project.")
        return {"project": project, "name": name, "events": events}


def demo():
    """The same commands as a real handoff, using a four-frame rotating light."""
    with closing(sqlite3.connect(":memory:")) as db:
        book = Ledger(db, create=True)
        run = ("beacon", "loop")
        book.post(*run, "maker", "intent", "Turn a light a quarter turn per frame.", peer="critic")
        book.post("poster", "loop", "critic", "intent", "Draw a beacon for a print.", peer="maker")
        first = [0, 90, 180, 270, 360]
        book.post(*run, "maker", "checkpoint", "One full turn.", evidence=f"angles = {first}")
        waiting = book.board("beacon", pending=True)
        other = book.board("poster")
        if first[0] % 360 == first[-1] % 360:
            book.post(*run, "critic", "CONCERN", "360 and 0 coincide. The loop stalls for one frame.",
                      revision=1)
        fixed = first[:-1]
        book.post(*run, "maker", "revise", "Drop the duplicate endpoint.", evidence=f"angles = {fixed}")
        steps = [(b - a) % 360 for a, b in zip(fixed, fixed[1:] + fixed[:1])]
        if steps == [90] * 4:
            book.post(*run, "critic", "ACKNOWLEDGED", f"Steps including wrap = {steps}.", revision=2)
        return {"waiting": waiting, "other_project": other, "history": book.show(*run),
                "final": book.board("beacon")}


def display(result):
    print("BRAINMELD   /   beacon · loop   /   synthetic review")
    for entry in result["history"]["events"]:
        print(f'\n{entry["seq"]:02}  {entry["actor"]:7} {entry["kind"]:13}  {entry["status"]}')
        print("    " + entry["message"])
        if entry["evidence"]:
            print("    " + entry["evidence"])
        if entry["seq"] == 2:
            pending = result["waiting"]["runs"][0]
            other = result["other_project"]["runs"][0]
            print(f'    beacon/loop → {pending["peer"]} owes a receipt for r{pending["revision"]}')
            print(f'    poster/loop → {other["status"]} in a separate project')
    print(f'\nOpen receipts in beacon   {result["final"]["pending_receipts"]}')


def open_ledger(path, action):
    """Never initialize an existing file, even an empty one."""
    if path.is_symlink():
        raise ValueError("Choose a regular ledger file.")
    if action == "start":
        try:
            with path.open("xb"):
                pass
        except FileExistsError:
            pass
        else:
            return sqlite3.connect(path.absolute().as_uri() + "?mode=rw", uri=True), True
    if not path.is_file():
        raise ValueError("No ledger at that path. Create it with start.")
    # Check our marker before SQLite can create a journal or sidecars.
    with path.open("rb") as src:
        header = src.read(72)
    if not header.startswith(b"SQLite format 3\0") or header[68:72] != APP_ID.to_bytes(4, "big"):
        raise ValueError("Not a Brainmeld ledger. Choose a new file.")
    mode = "ro" if action in ("board", "show") else "rw"
    return sqlite3.connect(path.absolute().as_uri() + "?mode=" + mode, uri=True), False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="Explicit local ledger file for non-demo commands")
    commands = parser.add_subparsers(dest="action", required=True)
    example = commands.add_parser("demo", help="Run a synthetic handoff entirely in memory")
    example.add_argument("--json", action="store_true", help="Print the full demo record")
    for action in ("board", "show", "start", "checkpoint", "review", "revise"):
        cmd = commands.add_parser(action)
        cmd.add_argument("project")
        if action == "board":
            cmd.add_argument("--limit", type=int, default=5)
            cmd.add_argument("--pending", action="store_true")
            continue
        cmd.add_argument("name")
        if action == "show":
            continue
        cmd.add_argument("actor")
        if action == "start":
            cmd.add_argument("peer")
        if action == "review":
            cmd.add_argument("revision", type=int)
            cmd.add_argument("verdict", choices=VERDICTS)
        cmd.add_argument("message")
        if action in ("checkpoint", "revise"):
            cmd.add_argument("--evidence", required=True)
    args = parser.parse_args()
    if args.action == "demo":
        if args.db:
            parser.error("demo uses memory only. Omit --db.")
        result = demo()
        if not args.json:
            display(result)
            return
    else:
        if not args.db:
            parser.error("Put --db FILE before the command.")
        if args.action == "start":
            label(args.project)
            label(args.name)
            note(args.message)
            if label(args.actor) == label(args.peer):
                raise ValueError("Choose a distinct peer.")
        connection, create = open_ledger(args.db, args.action)
        with closing(connection) as db:
            book = Ledger(db, create=create)
            if args.action == "board":
                result = book.board(args.project, args.limit, args.pending)
            elif args.action == "show":
                result = book.show(args.project, args.name)
            else:
                kind = {"start": "intent", "review": getattr(args, "verdict", None)}.get(
                    args.action, args.action)
                result = book.post(args.project, args.name, args.actor, kind, args.message,
                                   peer=getattr(args, "peer", None), evidence=getattr(args, "evidence", None),
                                   revision=getattr(args, "revision", None))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, sqlite3.Error, OSError) as exc:
        sys.exit(f"brainmeld: {exc}")
