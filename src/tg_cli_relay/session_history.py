"""Read-only, bounded native session history; never invoke a provider."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import deque
from pathlib import Path

from tg_cli_relay.conversation_context import PREF, _excerpt

PROVIDERS = ("codex", "claude", "cursor", "opencode", "antigravity")
MAX_RECORD = 65536


def _roots(provider: str) -> list[Path]:
    configured = os.environ.get(f"TGR_HISTORY_{provider.upper()}_ROOT", "")
    if configured:
        return [Path(configured).expanduser()]
    if provider == "codex":
        base = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))).expanduser()
        return [base / "sessions", base / "archived_sessions"]
    if provider == "claude":
        return [Path(os.environ.get("CLAUDE_CONFIG_DIR", str(Path.home() / ".claude"))).expanduser() / "projects"]
    return []


def _native_files(provider: str, sid: str) -> list[Path]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", sid) or sid == "active":
        return []
    found = set()
    for root in _roots(provider):
        root = root.resolve()
        if not root.is_dir():
            continue
        for path in root.rglob("*.jsonl"):
            if path.name != f"{sid}.jsonl" and not (
                provider == "codex" and path.name.startswith("rollout-")
                and path.name.endswith(f"-{sid}.jsonl")
            ):
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                continue
            if path.is_file():
                found.add(path.resolve())
    return sorted(found)


def _records(path: Path):
    # Read one record at a time; discard oversize records without loading them.
    with path.open("rb") as stream:
        while True:
            line = stream.readline(MAX_RECORD + 1)
            if not line:
                break
            if len(line) > MAX_RECORD:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(MAX_RECORD + 1)
                yield "[Oversize native record omitted]"
                continue
            yield line.decode("utf-8", "replace").rstrip("\r\n")


def read_history(db: Path, thread: str, provider: str, sid: str, *,
                 info: bool = False, tail: int = 20, offset: int = 0,
                 search: str | None = None) -> dict:
    if provider not in PROVIDERS or not 1 <= tail <= 50 or offset < 0:
        raise ValueError("Invalid provider, tail (1–50), or offset")
    # Exact thread/provider/session binding; never search unregistered IDs.
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        row = conn.execute("SELECT session_id,workspace FROM sessions WHERE thread_key=? AND backend=?", (thread, provider)).fetchone()
        if not row or row[0] != sid:
            raise ValueError("Session is not registered for this thread and provider")
        context = conn.execute("SELECT value FROM preferences WHERE thread_key=? AND key=?", (thread, PREF)).fetchone()
    files = _native_files(provider, sid)
    result = {"provider": provider, "session_id": sid, "workspace": row[1]}
    if len(files) == 1:
        result["source"] = "native_jsonl"
        result["path"] = str(files[0])
        if info:
            return result
        records = _records(files[0])
    else:
        # A partial fallback is explicitly labelled; no guessing among files.
        result["source"] = "relay_excerpt"
        result["warning"] = "Native history unavailable or ambiguous; fallback is bounded and incomplete."
        if info:
            return result
        state = json.loads(context[0]) if context else {}
        records = (json.dumps(entry, ensure_ascii=False) for entry in state.get("turns", [])
                   if entry.get("provider") == provider and entry.get("session_id") == sid)
    # offset counts matching records from the end; keep bounded memory.
    if offset > 10000:
        raise ValueError("Offset exceeds 10000; narrow with --search")
    selected = deque(maxlen=tail + offset)
    count = 0
    for record in records:
        if search and search.casefold() not in record.casefold():
            continue
        count += 1
        selected.append(_excerpt(record, 2000))
    end = max(0, len(selected) - offset)
    result["records"] = list(selected)[max(0, end - tail):end]
    result["matching_records"] = count
    result["next_offset"] = offset + tail if count > offset + tail else None
    return result
