"""Loopback session browser and same-origin terminal launcher."""
import json
import secrets
import sqlite3
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import terminal
from .codex import codex
from .model import matches
from .sources import agy, cursor

SOURCES = {"Codex": codex, "agy": agy, "Cursor": cursor}
STATIC = Path(__file__).with_name("static")
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css"), "/icons.svg": ("icons.svg", "image/svg+xml")}


def collect(home, root="", exact=False):
    sessions, warnings = [], []
    for name, read in SOURCES.items():
        try:
            for item in read(home):
                if not root or any(matches(p, root, exact) for p in item.paths):
                    sessions.append(item)
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError) as exc:
            warnings.append(f"{name} 部分数据读取失败（{type(exc).__name__}）")
    return sorted(sessions, key=lambda s: s.updated, reverse=True), warnings


def payload(home, root, exact, *, resume=None):
    items, warnings = collect(home, root, exact)
    if resume is not None:
        matches = [s for s in items if (s.provider, s.id) == resume]
        return matches[0] if len(matches) == 1 else None
    return dict(sessions=[dict(provider=s.provider, id=s.id, title=s.title,
                               paths=s.paths, updated=s.updated, messages=s.messages,
                               command=s.command, note=s.note,
                               missing=not s.paths or not Path(s.paths[0]).is_dir()) for s in items],
                home=str(home), root=root, exact=exact, warnings=warnings)


def make_server(port, load):
    lock = threading.Lock()
    opening = threading.Lock()
    token = secrets.token_hex(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def local_host(self):
            return self.headers.get("Host") in {
                f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")
            }

        def do_POST(self):
            if self.path != "/api/resume":
                return self.send_error(404)
            if (not self.local_host()
                    or self.headers.get("Origin") != "http://" + self.headers["Host"]
                    or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
                    or self.headers.get("X-CLI-Sessions") != token
                    or self.headers.get_content_type() != "application/json"):
                return self.send_error(403)
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= 1024:
                    raise ValueError()
                req = json.loads(self.rfile.read(n))
                if (not isinstance(req, dict) or set(req) != {"provider", "id", "choose"}
                        or not isinstance(req["provider"], str) or not isinstance(req["id"], str)
                        or not isinstance(req["choose"], bool)):
                    raise ValueError()
            except (ValueError, RecursionError):
                return self.send_error(400)
            if not opening.acquire(blocking=False):
                return self.reply(409, "正在打开另一个会话。")
            try:
                with lock:
                    item = load(resume=(req["provider"], req["id"]))
                if item is None:
                    return self.reply(404, "会话已失效或超出目录范围，请刷新列表。")
                name = terminal.launch(item, req["choose"])
                self.reply(200, f"{name} 已进入项目并发出恢复命令。")
            except terminal.LaunchError as exc:
                self.reply(422, str(exc))
            except (OSError, subprocess.TimeoutExpired):
                self.reply(503, "无法启动终端，请检查应用、目录权限或手动复制命令。")
            finally:
                opening.release()

        def reply(self, status, message):
            self.respond(status, "application/json", json.dumps({"message": message}).encode())

        def do_GET(self):
            if not self.local_host():
                return self.send_error(403)
            path = urlsplit(self.path).path
            if path == "/api/sessions":
                if (self.headers.get("X-CLI-Sessions") != "1"
                        or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
                    return self.send_error(403)
                with lock:
                    name = terminal.detect()
                    page = dict(load(), terminal=name, resumeToken=token if name else "")
                    data = json.dumps(page, ensure_ascii=False).encode("utf-8", "replace")
                mime = "application/json"
            elif path in FILES:
                file, mime = FILES[path]
                data = (STATIC / file).read_bytes()
            else:
                return self.send_error(404)
            self.respond(200, mime, data)

        def respond(self, status, mime, data):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; object-src 'none'; base-uri 'none'; "
                             "frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
