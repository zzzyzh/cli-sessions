import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cli_sessions.codex import codex


class CodexTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "other codex"
        self.logs = self.root / "sessions"
        self.logs.mkdir(parents=True)
        env = patch.dict(os.environ, CODEX_HOME=str(self.root))
        env.start()
        self.addCleanup(env.stop)

    def index(self, path):
        with closing(sqlite3.connect(self.root / "state_10.sqlite")) as db:
            db.execute("""CREATE TABLE threads (
                id TEXT, source TEXT, archived INTEGER, cwd TEXT, name TEXT,
                title TEXT, updated_at_ms INTEGER, rollout_path TEXT)""")
            for sid, source, archived in [
                ("one", "cli", 0), ("old", "cli", 1), ("child", "subagent", 0),
                ("desktop", "vscode", 0), ("script", "exec", 0),
            ]:
                db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?,?,?)",
                           (sid, source, archived, "/a b", "Renamed", "Initial",
                            1750000000100, str(path)))
            db.commit()

    def test_indexed_messages(self):
        self.index(self.logs / "rollout-one.jsonl")
        (self.root / "state_9.sqlite").touch()
        with closing(sqlite3.connect(self.root / "thread_history_1.sqlite")) as db:
            db.execute("""CREATE TABLE thread_items (
                thread_id TEXT, rollout_ordinal INTEGER, item_type TEXT, item_json TEXT)""")
            for sid, pos, kind, body in [
                ("one", 3, "agentMessage", {"text": "Answer"}),
                ("one", 2, "reasoning", {"text": "Private"}),
                ("one", 1, "userMessage", {"content": [
                    {"type": "text", "text": "Question"}, {"type": "image", "url": "x"}]}),
                ("child", 0, "agentMessage", {"text": "Other"}),
            ]:
                db.execute("INSERT INTO thread_items VALUES (?,?,?,?)",
                           (sid, pos, kind, json.dumps(body)))
            db.commit()
        with patch("cli_sessions.codex._rollout", side_effect=AssertionError):
            session, = codex(self.home)
        self.assertEqual(session.id, "one")
        self.assertEqual(session.title, "Renamed")
        self.assertEqual(session.paths, ["/a b"])
        self.assertEqual(session.updated, 1750000000.1)
        self.assertEqual(session.messages, [("user", "Question"), ("assistant", "Answer")])

    def log(self, source="cli"):
        path = self.logs / f"rollout-{source}.jsonl"
        rows = [
            ("session_meta", {"id": "one", "source": source, "cwd": "/test"}),
            ("response_item", {"type": "message", "role": "user",
                               "content": [{"type": "input_text", "text": "Question"}]}),
            ("event_msg", {"type": "user_message", "message": "Question"}),
            ("event_msg", {"type": "agent_message", "message": "Answer"}),
        ]
        path.write_text("".join(json.dumps({"type": kind, "payload": data}) + "\n"
                                for kind, data in rows) + '{"truncated":')
        return path

    def test_legacy_logs(self):
        self.log("vscode")
        self.log()
        session, = codex(self.home)
        self.assertEqual(session.paths, ["/test"])
        self.assertEqual(session.messages, [("user", "Question"), ("assistant", "Answer")])

    @unittest.skipUnless(shutil.which("zstd"), "zstd unavailable")
    def test_compressed_rollout_when_history_missing(self):
        path = self.log()
        self.index(path)
        subprocess.run(["zstd", "-q", "--rm", str(path)], check=True)
        session, = codex(self.home)
        self.assertEqual(session.messages, [("user", "Question"), ("assistant", "Answer")])

    def test_missing_log_preserves_index(self):
        self.index(self.logs / "missing.jsonl")
        session, = codex(self.home)
        self.assertTrue(session.note)
        self.assertEqual(session.messages, [])
