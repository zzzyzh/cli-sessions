"""Read Antigravity CLI and Cursor Agent history without invoking either CLI."""
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
from urllib.parse import unquote, urlsplit

from .model import Session, database, timestamp


def _json(value, default):
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return default


def _read(path, default):
    try:
        return _json(path.read_bytes(), default)
    except OSError:
        return default


def _workspaces(value):
    uris = _json(value, [value])
    if isinstance(uris, str):
        uris = [uris]
    paths = []
    for uri in uris if isinstance(uris, list) else []:
        if not isinstance(uri, str):
            continue
        if uri.startswith("file:"):
            parsed = urlsplit(uri)
            if parsed.netloc not in ("", "localhost"):
                continue
            uri = unquote(parsed.path)
        if os.path.isabs(uri) and uri not in paths:
            paths.append(uri)
    return paths


def _agy_messages(db, session_id):
    # FTS groups speakers separately. Offsets are UTF-8 bytes, not characters.
    steps = {}
    try:
        rows = db.execute(
            "SELECT * FROM conversations_fts WHERE conversation_id=? "
            "AND chunk_index>=0 ORDER BY chunk_index", (session_id,)
        )
        for row in rows:
            chunk = dict(row)
            for source, role in (("user", "user"), ("agent", "assistant")):
                body = chunk.get(source + "_body")
                if not body:
                    continue
                data = body.encode() if isinstance(body, str) else bytes(body)
                offsets = _json(chunk.get(source + "_step_byte_offsets"), [])
                if not offsets:
                    offsets = [[chunk.get("chunk_first_step", chunk["chunk_index"]), 0]]
                for index, (step, start) in enumerate(offsets):
                    end = offsets[index + 1][1] if index + 1 < len(offsets) else len(data)
                    text = data[start:end].decode(errors="replace").strip()
                    if text:
                        steps[step, role] = text
    except (sqlite3.Error, TypeError, ValueError, IndexError, KeyError):
        # Some installations only have the summaries table.
        return []
    return [(role, steps[step, role]) for step, role in sorted(steps)]


def agy(home: Path):
    root = home / ".gemini/antigravity-cli"
    index = root / "conversation_summaries.db"
    if not index.is_file():
        return
    with database(index) as db:
        for row in db.execute("SELECT * FROM conversation_summaries"):
            info = dict(row)
            sid = info["conversation_id"]
            if not sid or Path(sid).name != sid or info.get("nesting_depth"):
                continue
            if not info.get("step_count", 1) or info.get("parent_conversation_id"):
                continue
            if not any((root / "conversations" / (sid + ext)).is_file()
                       for ext in (".db", ".pb")):
                continue
            messages = _agy_messages(db, sid)
            preview = info.get("preview") or ""
            title = info.get("title") or preview or (messages[0][1] if messages else sid)
            yield Session(
                provider="agy", id=sid, title=title,
                paths=_workspaces(info.get("workspace_uris")),
                updated=timestamp(info["last_modified_time"]),
                messages=messages or ([("user", preview)] if preview else []),
                note="" if messages else "agy 尚未建立对话索引，仅显示摘要。",
            )


def _cursor_executable(home):
    # Some installations redirect cursor-agent to the Grok host. The two
    # executables use different local session stores despite sharing a flag.
    launcher = shutil.which("cursor-agent")
    if launcher and ".grok" in Path(launcher).resolve().parts:
        versions = home / ".local/share/cursor-agent/versions"
        for binary in sorted(versions.glob("[0-9]*/cursor-agent"), reverse=True):
            if binary.is_file() and os.access(binary, os.X_OK):
                return str(binary), "cursor-agent 已指向 Grok，恢复命令使用本机原版 Cursor CLI。"
        return "cursor-agent", "cursor-agent 已指向 Grok，请先切回原版 Cursor CLI。"
    return "cursor-agent", ""


def _cursor_text(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(part["text"] for part in content
                     if isinstance(part, dict) and part.get("type") == "text"
                     and isinstance(part.get("text"), str))


def _cursor_messages(path):
    messages = []
    if path.is_file():
        try:
            with database(path) as db:
                # Blob storage also contains binary records, system prompts,
                # tool results and internal reasoning. Only display chat text.
                rows = db.execute(
                    "SELECT data FROM blobs WHERE substr(CAST(data AS BLOB),1,1)=x'7B' "
                    "ORDER BY rowid"
                )
                for (blob,) in rows:
                    item = _json(blob, {})
                    role = item.get("role") if isinstance(item, dict) else None
                    if role not in ("assistant", "user"):
                        continue
                    text = _cursor_text(item.get("content")).strip()
                    if role == "user":
                        query = re.search(r"<user_query>(.*?)</user_query>", text, re.S)
                        if query:
                            text = query[1].strip()
                        elif text.startswith("<"):
                            continue
                    if text and (not messages or messages[-1] != (role, text)):
                        messages.append((role, text))
        except (sqlite3.Error, OSError):
            pass
    if any(role == "user" for role, _ in messages):
        return messages
    prompts = _read(path.with_name("prompt_history.json"), [])
    if isinstance(prompts, list):
        return [("user", text.strip()) for text in prompts
                if isinstance(text, str) and text.strip()]
    return []


def cursor(home: Path):
    root = home / ".cursor/chats"
    executable, note = _cursor_executable(home)
    for path in root.glob("*/*/meta.json"):
        meta = _read(path, {})
        if not isinstance(meta, dict) or not meta.get("hasConversation", True):
            continue
        store = path.with_name("store.db")
        messages = _cursor_messages(store)
        if not messages and not store.is_file():
            continue
        sid = path.parent.name
        first = next((text for role, text in messages if role == "user"), sid)
        cwd = meta.get("cwd")
        yield Session(
            provider="cursor", id=sid, title=meta.get("title") or first,
            paths=[cwd] if isinstance(cwd, str) and cwd else [],
            updated=timestamp(meta.get("updatedAtMs") or meta.get("createdAtMs") or 0),
            messages=messages, executable=executable, note=note,
        )
