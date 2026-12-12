"""Read Codex CLI conversations without loading Desktop, tool or reasoning logs."""

import json
import os
import sqlite3
import subprocess
from contextlib import contextmanager
from pathlib import Path

from .model import Session, database, timestamp


def _latest(root, prefix):
    versions = {int(p.stem[len(prefix):]): p for p in root.glob(prefix + "*.sqlite")
                if p.stem[len(prefix):].isdigit()}
    return versions[max(versions)] if versions else None


def _threads(root):
    path = _latest(root, "state_")
    if path:
        try:
            with database(path) as db:
                columns = {row[1] for row in db.execute("PRAGMA table_info(threads)")}
                if {"id", "source"} <= columns:
                    fields = columns & {"id", "cwd", "title", "name", "first_user_message",
                                        "updated_at", "updated_at_ms", "rollout_path"}
                    where = "source='cli'"
                    if "archived" in columns:
                        where += " AND archived=0"
                    query = f"SELECT {','.join(sorted(fields))} FROM threads WHERE {where}"
                    return [dict(row) for row in db.execute(query)]
        except (OSError, sqlite3.Error):
            pass  # A missing or incompatible index can be rebuilt from rollouts in memory.
    return None


def _parse(raw):
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except (ValueError, TypeError, RecursionError):
        return {}


def _text(parts):
    if isinstance(parts, str):
        return parts.strip()
    if not isinstance(parts, list):
        return ""
    return "\n".join(part["text"] for part in parts if isinstance(part, dict)
                     and part.get("type") in ("text", "input_text", "output_text")
                     and isinstance(part.get("text"), str)).strip()


def _history(db, thread_id):
    messages = []
    if db is None:
        return messages
    try:
        rows = db.execute("""
            SELECT item_type, item_json FROM thread_items
            WHERE thread_id=? AND item_type IN ('userMessage', 'agentMessage')
            ORDER BY rollout_ordinal
        """, (thread_id,))
        for kind, raw in rows:
            item = _parse(raw)
            user = kind == "userMessage"
            body = _text(item.get("content" if user else "text"))
            if body:
                messages.append(("user" if user else "assistant", body))
    except sqlite3.Error:
        return []
    return messages


@contextmanager
def _open_log(path):
    if path.suffix != ".zst":
        with path.open("rb") as stream:
            yield stream
        return
    try:
        from compression import zstd  # Python 3.14+
    except ImportError:
        with subprocess.Popen(["zstd", "-dc", "--", str(path)], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as proc:
            with proc.stdout as stream:
                yield stream
    else:
        with zstd.open(path, "rb") as stream:
            try:
                yield stream
            except zstd.ZstdError as exc:
                raise OSError("Invalid compressed rollout") from exc


def _rollout(path, thread_id=None):
    """Use explicit chat events where available, avoiding duplicate response items."""
    events, responses = [], []
    with _open_log(path) as stream:
        first = _parse(stream.readline())
        meta = first.get("payload")
        if first.get("type") != "session_meta" or not isinstance(meta, dict):
            return None
        source = meta.get("source")
        if source != "cli" and not (source is None and meta.get("originator") in
                                    ("codex_cli_rs", "codex-tui", "codex_cli")):
            return None
        sid = meta.get("id") or meta.get("session_id")
        if not isinstance(sid, str) or not sid or (thread_id and sid != thread_id):
            return None
        updated = first.get("timestamp") or meta.get("timestamp")
        for line in stream:
            row = _parse(line)
            payload = row.get("payload")
            if not isinstance(payload, dict):
                continue
            updated = row.get("timestamp") or updated
            kind = payload.get("type")
            if row.get("type") == "event_msg" and kind in ("user_message", "agent_message"):
                body = _text(payload.get("message"))
                if body:
                    events.append(("user" if kind == "user_message" else "assistant", body))
            elif row.get("type") == "response_item" and kind == "message":
                role = payload.get("role")
                if role not in ("user", "assistant"):
                    continue
                body = _text(payload.get("content"))
                if role == "user" and body.startswith(("# AGENTS.md instructions",
                                                       "<environment_context>", "<permissions ")):
                    continue
                if body:
                    responses.append((role, body))
    # Some older versions emitted events for just one side of the conversation.
    event_roles = {role for role, _ in events}
    response_roles = {role for role, _ in responses}
    messages = responses if response_roles > event_roles else events
    return {"id": sid, "cwd": meta.get("cwd"), "updated_at": updated or path.stat().st_mtime}, messages


def _session(row, messages):
    first = next((text for role, text in messages if role == "user"), "")
    title = row.get("name") or row.get("title") or first or row.get("first_user_message")
    if not title and not messages:
        return None
    cwd = row.get("cwd")
    return Session(provider="codex", id=row["id"], title=title or "Codex",
                   paths=[cwd] if isinstance(cwd, str) and cwd else [],
                   updated=timestamp(row.get("updated_at_ms") or row.get("updated_at")),
                   messages=messages, note="" if messages else "仅有 Codex 会话索引，无法读取正文。")


def _from_index(root, threads, db):
    directory = (root / "sessions").resolve()
    for row in threads:
        messages = _history(db, row["id"])
        if not messages and row.get("rollout_path"):
            try:
                path = (root / row["rollout_path"]).resolve()
                if not path.exists() and path.suffix == ".jsonl":
                    path = Path(str(path) + ".zst").resolve()
                if path.is_relative_to(directory) and path.is_file():
                    result = _rollout(path, row["id"])
                    if result:
                        messages = result[1]
            except OSError:
                pass
        session = _session(row, messages)
        if session:
            yield session


def codex(home: Path):
    root = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser()
    threads = _threads(root)
    if threads is not None:
        history = _latest(root, "thread_history_")
        if history:
            try:
                with database(history) as db:
                    yield from _from_index(root, threads, db)
                return
            except (OSError, sqlite3.Error):
                pass
        yield from _from_index(root, threads, None)
        return

    seen = set()
    for path in (root / "sessions").rglob("rollout-*.jsonl*"):
        if path.is_symlink() or not path.name.endswith((".jsonl", ".jsonl.zst")):
            continue
        try:
            result = _rollout(path)
        except OSError:
            continue
        if result:
            session = _session(*result)
            if session and session.id not in seen:
                seen.add(session.id)
                yield session
