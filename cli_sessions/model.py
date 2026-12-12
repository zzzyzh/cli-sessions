"""Shared read-only storage helpers and normalized sessions."""
import math
import os
import re
import shlex
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@contextmanager
def database(path):
    path = Path(path).absolute()
    # A standalone DB in WAL mode may otherwise require creating sidecar files.
    mode = "mode=ro" if Path(str(path) + "-wal").exists() else "mode=ro&immutable=1"
    with closing(sqlite3.connect(path.as_uri() + "?" + mode, uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        yield db


def timestamp(value):
    try:
        number = float(value)
        if math.isfinite(number) and 0 < number < 1e14:
            return number / 1000 if number >= 1e11 else number
    except (TypeError, ValueError, OverflowError):
        try:
            date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return date.timestamp() if date.year >= 1970 else 0
        except (ValueError, OSError, OverflowError):
            pass
    return 0


def normalize(path):
    return os.path.normpath(os.path.abspath(os.path.expanduser(path)))


def matches(path, root, exact=False):
    return path == root or (not exact and os.path.commonpath([path, root]) == root)


COMMANDS = {"codex": ("codex", "resume"), "agy": ("agy", "--resume"),
            "cursor": ("cursor-agent", "--resume")}


@dataclass
class Session:
    provider: str
    id: str
    title: str
    paths: list[str]
    updated: float
    messages: list[tuple[str, str]]
    executable: str = ""
    note: str = ""

    def __post_init__(self):
        self.paths = list(dict.fromkeys(normalize(p) for p in self.paths if p and os.path.isabs(p)))
        self.title = " ".join((self.title or next(
            (v for k, v in self.messages if k == "user" and v.strip()), ""
        )).split())[:160] or "未命名会话"

    @property
    def command(self):
        exe, flag = COMMANDS[self.provider]
        words = [self.executable or exe, flag, self.id]
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9._:-]*", self.id):
            return ""
        if self.paths:
            words = ["cd", "--", self.paths[0]] + words
        if any(not part.isprintable() for part in words):
            return ""
        return (shlex.join(words[:3]) + " &&\n" + shlex.join(words[3:])
                if self.paths else shlex.join(words))

    def contains(self, query):
        q = query.casefold()
        return any(q in s.casefold() for s in [self.id, self.title, *self.paths]) or any(
            q in v.casefold() for _, v in self.messages)
