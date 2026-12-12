import http.client
import json
import shlex
import sqlite3
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cli_sessions.model import Session, database
from cli_sessions.server import make_server, payload


def example(path, provider="codex"):
    return Session(provider, "abc-123", "Demo", [path], 1234, [("user", "Find 这句话")])


class AppTests(unittest.TestCase):
    def test_scope(self):
        items = [example(p) for p in ("/work/app", "/work/app-old", "/work/app/src")]
        items.append(example("/other"))
        items[-1].paths.append("/work/app")
        with patch("cli_sessions.server.SOURCES", {"sample": lambda _: items}):
            data = payload(Path("/"), "/work/app", False)
            self.assertEqual(len(data["sessions"]), 3)
            self.assertEqual(len(payload(Path("/"), "/work/app", True)["sessions"]), 2)
            self.assertEqual(len(payload(Path("/"), "/missing", False)["sessions"]), 0)

    def test_resume_quotes_and_search(self):
        path = "/work/Carol's repo/$(echo demo)"
        for provider, expected in [("codex", ["codex", "resume"]), ("agy", ["agy", "--resume"]),
                                   ("cursor", ["cursor-agent", "--resume"])]:
            s = example(path, provider)
            self.assertEqual(shlex.split(s.command), ["cd", "--", path, "&&", *expected, s.id])
            for query in ["FIND", "这句", "ABC-", "Carol", "demo"]:
                self.assertTrue(s.contains(query))
            s.id = "--help"
            self.assertFalse(s.command)
        self.assertFalse(example("/x\nwhoami").command)

    def test_readonly(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.db"
            path.touch()
            with database(path) as db, self.assertRaises(sqlite3.OperationalError):
                db.execute("CREATE TABLE test(n int)")
            self.assertEqual(path.stat().st_size, 0)

    def test_loopback(self):
        with make_server(0, lambda: {"sessions": []}) as server:
            thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            try:
                for headers, status in [({}, 403), ({"Host": "other.invalid", "X-CLI-Sessions": "1"}, 403),
                                        ({"X-CLI-Sessions": "1", "Sec-Fetch-Site": "cross-site"}, 403),
                                        ({"X-CLI-Sessions": "1"}, 200)]:
                    conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                    conn.request("GET", "/api/sessions", headers=headers)
                    response = conn.getresponse()
                    self.assertEqual(response.status, status)
                    if status == 200:
                        self.assertEqual(response.getheader("Cache-Control"), "no-store")
                        self.assertEqual(json.loads(response.read()), {"sessions": []})
                    conn.close()
            finally:
                server.shutdown()
                thread.join()
