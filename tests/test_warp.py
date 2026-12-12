import http.client
import json
import shlex
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from cli_sessions import warp
from cli_sessions.model import Session
from cli_sessions.server import make_server, payload


def demo(path, provider="codex"):
    return Session(provider, "test-42", "Example", [str(path)], 42, [])


class WarpTests(unittest.TestCase):
    def test_only_terminal_pane(self):
        config = warp.tab_config(demo("/project"), "/project", "/tmp/ready")
        self.assertEqual(config.count("[[panes]]"), 1)
        self.assertEqual([line for line in config.splitlines() if line.startswith("type =")],
                         ['type = "terminal"'])

    def test_tab_command(self):
        directory = "/projects/中文 'repo' $(echo example)"
        for source, flag in [("codex", "resume"), ("agy", "--resume"), ("cursor", "--resume")]:
            item = demo(directory, source)
            item.executable = "/Applications/Example CLI/" + source
            text = warp.tab_config(item, directory, "/tmp/ready")
            line = next(line for line in text.splitlines() if line.startswith("commands = "))
            command, = json.loads(line.split(" = ", 1)[1])
            self.assertEqual(shlex.split(command), [
                "cd", "--", directory, "&&", "/usr/bin/touch", "/tmp/ready", "&&",
                item.executable, flag, "test-42",
            ])

    def test_block_invalid_values(self):
        for path in ["/work/{{name}}", "/test\ncommand"]:
            with self.assertRaises(warp.LaunchError):
                warp.tab_config(demo(path), path, "/tmp/ready")
        item = demo("/work")
        item.id = "--option"
        with self.assertRaises(warp.LaunchError):
            warp.tab_config(item, "/work", "/tmp/ready")

    @patch("sys.platform", "darwin")
    @patch("cli_sessions.warp.choose_directory")
    def test_missing_folder_requires_opt_in(self, picker):
        with tempfile.TemporaryDirectory() as home:
            item = demo(Path(home) / "moved")
            with self.assertRaises(warp.LaunchError):
                warp.launch(item)
            picker.assert_not_called()
            picker.side_effect = warp.LaunchError("cancel")
            with self.assertRaisesRegex(warp.LaunchError, "cancel"):
                warp.launch(item, choose=True)
            picker.assert_called_once()

    @patch("sys.platform", "darwin")
    @patch("cli_sessions.warp.time.sleep")
    def test_cleanup_on_open_error(self, sleep):
        with tempfile.TemporaryDirectory() as folder, patch.object(Path, "home", return_value=Path(folder)):
            configs = Path(folder) / ".warp/tab_configs"

            def fail(args, **kwargs):
                self.assertEqual(args[:3], ["/usr/bin/open", "-b", "dev.warp.Warp-Stable"])
                self.assertTrue(args[3].startswith("warp://tab_config/cli_sessions_"))
                self.assertEqual(len(list(configs.glob("*.toml"))), 1)
                return subprocess.CompletedProcess(args, 1)

            with patch("subprocess.run", side_effect=fail), self.assertRaises(warp.LaunchError):
                warp.launch(demo(folder))
            self.assertEqual(list(configs.iterdir()), [])

    @patch("sys.platform", "darwin")
    @patch("cli_sessions.warp.launch")
    def test_resume_request(self, launch):
        item = demo("/work/app")
        other = demo("/work/other", "agy")
        with patch("cli_sessions.server.SOURCES", {"test": lambda _: [item, other]}):
            def load(resume=None):
                return payload(Path("/"), "/work/app", True, resume=resume)

            with make_server(0, load) as server:
                thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
                thread.start()
                try:
                    host, port = server.server_address

                    def request(method, path, headers, body=None):
                        client = http.client.HTTPConnection(host, port, timeout=3)
                        try:
                            client.request(method, path, body, headers)
                            response = client.getresponse()
                            return response.status, response.read()
                        finally:
                            client.close()

                    _, data = request("GET", "/api/sessions", {"X-CLI-Sessions": "1"})
                    headers = {"X-CLI-Sessions": json.loads(data)["warpToken"],
                               "Content-Type": "application/json", "Origin": f"http://{host}:{port}"}
                    body = {"id": item.id, "provider": item.provider, "choose": False}
                    for change, fields, status in [
                        ({"Origin": "http://other.invalid"}, {}, 403),
                        ({"X-CLI-Sessions": "bad"}, {}, 403),
                        ({}, {"command": "example"}, 400),
                        ({}, {"path": "/another"}, 400),
                        ({}, {"provider": "agy"}, 404),
                        ({}, {"id": "nonexistent"}, 404),
                        ({}, {}, 200),
                    ]:
                        code, _ = request("POST", "/api/resume", headers | change, json.dumps(body | fields))
                        self.assertEqual(code, status)
                    launch.assert_called_once_with(item, False)
                finally:
                    server.shutdown()
                    thread.join()
