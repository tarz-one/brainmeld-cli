"""Offline regression suite. Only synthetic fixtures and temporary files."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import brainmeld as bm

SCRIPT = Path(__file__).with_name("brainmeld.py").resolve()


class Smoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Blackboard tests ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "test board.sqlite"

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT), *args],
                                cwd=self.root, capture_output=True, timeout=10, encoding="utf-8")
        self.assertEqual(result.returncode == 0, ok, (args, result.stderr))
        if not ok:
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        return json.loads(result.stdout)

    def test_demo(self):
        result = self.cli("demo", "--json")
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(result["waiting"]["pending_receipts"], 1)
        self.assertEqual(result["other_project"]["pending_receipts"], 0)
        self.assertEqual(result["final"]["pending_receipts"], 0)
        self.assertEqual([row["status"] for row in result["history"]["events"]],
                         ["ACTIVE", bm.PENDING, bm.CHALLENGE, bm.PENDING, "COMPLETE"])

    def test_protect_unrelated_database(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE art (title TEXT)")
        before = self.path.read_bytes()
        for args in [("board", "poster"), ("show", "poster", "loop"),
                     ("start", "poster", "loop", "a", "b", "Hello")]:
            self.assertIn("Not a Brainmeld ledger", self.cli("--db", self.path, *args, ok=False))
            self.assertEqual(before, self.path.read_bytes())
            self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_missing_and_empty(self):
        self.cli("--db", self.path, "board", "art", ok=False)
        self.cli("--db", self.path, "start", "art", "x", "a", "a", "No peer", ok=False)
        self.assertFalse(self.path.exists())
        self.path.touch()
        self.cli("--db", self.path, "start", "art", "x", "a", "b", "Already exists", ok=False)
        self.assertEqual(self.path.stat().st_size, 0)

    def test_real_cli(self):
        def call(*args, **kw):
            return self.cli("--db", self.path, *args, **kw)

        call("start", "film", "cut", "editor", "viewer", "Edit the trailer")
        call("start", "print", "cut", "viewer", "editor", "Film on paper")
        call("checkpoint", "film", "cut", "editor", "Exported", "--evidence", "25 fps")
        call("review", "film", "cut", "editor", "1", "ACKNOWLEDGED", "Self", ok=False)
        self.assertEqual(call("board", "film", "--pending")["pending_receipts"], 1)
        self.assertFalse(call("board", "print", "--pending")["runs"])
        call("review", "film", "cut", "viewer", "1", "CONCERN", "Need 24 fps")
        call("revise", "film", "cut", "editor", "Re-exported", "--evidence", "24 fps")
        self.assertIn("Stale", call("review", "film", "cut", "viewer", "1",
                                    "ACKNOWLEDGED", "Old receipt", ok=False))
        call("review", "film", "cut", "viewer", "2", "ACKNOWLEDGED", "Correct rate")
        call("review", "film", "cut", "viewer", "2", "CONCERN", "Duplicate", ok=False)
        before = self.path.read_bytes()
        self.assertEqual(len(call("show", "film", "cut")["events"]), 5)
        self.assertEqual(call("board", "print")["runs"][0]["status"], "ACTIVE")
        self.assertEqual(call("board", "film")["runs"][0]["status"], "COMPLETE")
        self.assertEqual(before, self.path.read_bytes())
        for action in ("board", "show"):
            connection, fresh = bm.open_ledger(self.path, action)
            with closing(connection) as db:
                self.assertFalse(fresh)
                with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                    db.execute("CREATE TABLE forbidden (id INTEGER)")

    def test_bounds_and_challenges(self):
        with closing(sqlite3.connect(":memory:")) as db:
            book = bm.Ledger(db, create=True)
            for k in range(8):
                book.post("one", str(k), "a", "intent", "X"*4000, peer="b")
            page = book.board("one", limit=2)
            self.assertEqual(page["page"], {"total": 8, "returned": 2, "has_more": True})
            self.assertEqual(len(page["runs"][0]["intent"]), 96)
            self.assertEqual(len(book.show("one", "7")["events"][0]["message"]), 4000)
            with self.assertRaises(ValueError):
                book.post("one", "7", "b", "ACKNOWLEDGED", "Too early", revision=0)
            with self.assertRaises(ValueError):
                book.post("one", "7", "a", "checkpoint", "Empty proof", evidence=" ")
            with self.assertRaises(ValueError):
                book.show("two", "7")
            book.post("one", "7", "a", "checkpoint", "Draft", evidence="Sample")
            for i, verdict in enumerate(bm.VERDICTS[1:], 1):
                book.post("one", "7", "b", verdict, "Missing a check", revision=i)
                self.assertEqual(book.board("one")["pending_receipts"], 0)
                book.post("one", "7", "a", "revise", "Fixed", evidence="Added check")
                self.assertEqual(book.board("one")["pending_receipts"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
