"""A loopback-only, read-only browser. No user input is ever sent to a shell."""
import json
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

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


def payload(home, root, exact):
    items, warnings = collect(home, root, exact)
    return dict(sessions=[dict(provider=s.provider, id=s.id, title=s.title,
                               paths=s.paths, updated=s.updated, messages=s.messages,
                               command=s.command, note=s.note) for s in items],
                home=str(home), root=root, exact=exact, warnings=warnings)


def make_server(port, load):
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            hosts = {f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")}
            if self.headers.get("Host") not in hosts:
                return self.send_error(403)
            path = urlsplit(self.path).path
            if path == "/api/sessions":
                if (self.headers.get("X-CLI-Sessions") != "1"
                        or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
                    return self.send_error(403)
                with lock:
                    data = json.dumps(load(), ensure_ascii=False).encode("utf-8", "replace")
                mime = "application/json"
            elif path in FILES:
                file, mime = FILES[path]
                data = (STATIC / file).read_bytes()
            else:
                return self.send_error(404)
            self.send_response(200)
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
