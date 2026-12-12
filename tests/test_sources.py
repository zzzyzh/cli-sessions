"""Small, synthetic copies of the agy and Cursor CLI storage layouts."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cli_sessions.sources import agy, cursor


SESSION_ID = "11111111-2222-4333-8444-555555555555"
EMPTY_ID = "11111111-2222-4333-8444-666666666666"


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class SourceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.workspace = self.home / "示例 project"
        self.workspace.mkdir()

    def test_missing_directories(self):
        self.assertEqual(list(agy(self.home)), [])
        self.assertEqual(list(cursor(self.home)), [])

    def test_agy_uri_decoding_and_utf8_step_offsets(self):
        root = self.home / ".gemini" / "antigravity-cli"
        (root / "conversations").mkdir(parents=True)
        other = self.home / "other"
        other.mkdir()
        with closing(sqlite3.connect(root / "conversation_summaries.db")) as db:
            db.execute("""CREATE TABLE conversation_summaries (
                conversation_id TEXT PRIMARY KEY, workspace_uris TEXT,
                last_modified_time TEXT, title TEXT, preview TEXT,
                step_count INTEGER, nesting_depth INTEGER)""")
            db.execute("""CREATE TABLE conversations_fts (
                conversation_id TEXT, chunk_index INTEGER,
                user_body TEXT, agent_body TEXT,
                user_step_byte_offsets BLOB, agent_step_byte_offsets BLOB)""")
            for key, steps in [(SESSION_ID, 3), (EMPTY_ID, 0)]:
                (root / "conversations" / (key + ".db")).touch()
                db.execute("INSERT INTO conversation_summaries VALUES (?,?,?,?,?,?,?)", (
                    key, json.dumps([self.workspace.as_uri(), other.as_uri()]),
                    "2025-01-01 00:00:00+00:00", "测试排序" if steps else "",
                    "你好" if steps else "", steps, 0,
                ))
            # Offsets count UTF-8 bytes, including the separator.
            db.execute("INSERT INTO conversations_fts VALUES (?,?,?,?,?,?)", (
                SESSION_ID, 0, "你好\n继续\n", "收到\n",
                b"[[0,0],[2,7]]", b"[[1,0]]",
            ))
            db.commit()

        session, = agy(self.home)
        self.assertEqual(session.provider, "agy")
        self.assertEqual(session.id, SESSION_ID)
        self.assertEqual(session.paths, [str(self.workspace), str(other)])
        self.assertEqual(session.updated, 1735689600)
        self.assertEqual(session.messages, [
            ("user", "你好"), ("assistant", "收到"), ("user", "继续"),
        ])

    def cursor_chat(self, key=SESSION_ID, active=True):
        chat = self.home / ".cursor" / "chats" / ("a" * 32) / key
        chat.mkdir(parents=True)
        write_json(chat / "meta.json", {
            "hasConversation": active, "cwd": str(self.workspace),
            "createdAtMs": 1735689600000, "updatedAtMs": 1735689600123,
        })
        return chat

    def test_cursor_keeps_dialogue_only(self):
        chat = self.cursor_chat()
        with closing(sqlite3.connect(chat / "store.db")) as db:
            db.execute("CREATE TABLE blobs (id TEXT PRIMARY KEY, data BLOB)")
            messages = [
                ("system", "internal"),
                ("user", "<user_info>context</user_info>"),
                ("user", [{"type": "text", "text": "<user_query>列出文件</user_query>"}]),
                ("assistant", [{"type": "tool-call", "args": "internal"}]),
                ("tool", "internal"),
                ("assistant", [{"type": "text", "text": "有一个文件"}]),
            ]
            for i, (role, content) in enumerate(messages):
                blob = json.dumps({"role": role, "content": content}).encode()
                db.execute("INSERT INTO blobs VALUES (?, ?)", (str(i), blob))
            db.commit()

        session, = cursor(self.home)
        self.assertEqual(session.provider, "cursor")
        self.assertEqual(session.id, SESSION_ID)
        self.assertEqual(session.paths, [str(self.workspace)])
        self.assertEqual(session.updated, 1735689600.123)
        self.assertEqual(session.messages, [
            ("user", "列出文件"), ("assistant", "有一个文件"),
        ])

    def test_cursor_uses_original_executable_when_redirected(self):
        chat = self.cursor_chat()
        write_json(chat / "prompt_history.json", ["检查排版"])
        versions = self.home / ".local/share/cursor-agent/versions"
        for version in ["2025.01.01-a", "2025.02.01-b"]:
            binary = versions / version / "cursor-agent"
            binary.parent.mkdir(parents=True)
            binary.touch(mode=0o755)
        target = self.home / ".grok/bin/agent-host"
        target.parent.mkdir(parents=True)
        target.touch(mode=0o755)
        shim = self.home / "cursor-agent"
        shim.symlink_to(target)
        with patch("shutil.which", return_value=str(shim)):
            session, = cursor(self.home)
        self.assertEqual(session.executable, str(binary))
        self.assertIn(str(binary), session.command)
        self.assertNotIn(str(target), session.command)

    def test_cursor_prompt_fallback_excludes_empty_chats(self):
        chat = self.cursor_chat()
        write_json(chat / "prompt_history.json", ["检查排版"])
        empty = self.cursor_chat(EMPTY_ID, active=False)
        write_json(empty / "prompt_history.json", ["草稿"])
        session, = cursor(self.home)
        self.assertEqual(session.id, SESSION_ID)
        self.assertEqual(session.messages, [("user", "检查排版")])
