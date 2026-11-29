from __future__ import annotations

import asyncio
from types import SimpleNamespace

from tg_cli_relay import telegram_bot as tb
from tg_cli_relay.session_store import SessionStore


def _make_update(chat_id: int = 100, user_id: int = 1):
    replies: list[str] = []

    async def reply_text(text: str) -> None:
        replies.append(text)

    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=chat_id, type="private"),
        effective_user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(message_thread_id=None, reply_text=reply_text),
    )
    return update, replies


def test_model_numeric_and_name_selection(tmp_path, monkeypatch):
    db = tmp_path / "sessions.sqlite3"
    monkeypatch.setenv("TGR_SESSION_DB", str(db))
    monkeypatch.setenv("TGR_BACKEND", "codex")
    monkeypatch.setenv("TGR_ENABLED_BACKENDS", "codex,claude")
    monkeypatch.delenv("TGR_ALLOWED_TELEGRAM_USER_IDS", raising=False)
    tb._LAST_MODEL_CATALOG.clear()

    async def fake_live(backend):
        if backend == "codex":
            return ["gpt-5.5", "gpt-5.4", "gpt-5.4-mini"]
        if backend == "claude":
            return ["claude-opus-4-7", "claude-sonnet-4-6"]
        return []

    monkeypatch.setattr(tb, "_models_for_backend_live", fake_live)

    # 1. `/model` prints 1-based numbered list with (目前) marker.
    upd, replies = _make_update()
    asyncio.run(tb._cmd_model(upd, SimpleNamespace(args=[])))
    assert len(replies) == 1
    assert "  1. gpt-5.5" in replies[0]
    assert "  2. gpt-5.4" in replies[0]
    assert "  3. gpt-5.4-mini" in replies[0]
    assert "/model <編號或模型名>" in replies[0]

    # 2. `/model 3` selects 3rd model by number.
    upd, replies = _make_update()
    asyncio.run(tb._cmd_model(upd, SimpleNamespace(args=["3"])))
    assert "gpt-5.4-mini" in replies[0]
    assert "#3" in replies[0]
    store = SessionStore(db)
    assert store.get_pref("private:100", "model:codex") == "gpt-5.4-mini"

    # 3. `/model #1` and `/model 2.` also work.
    upd, replies = _make_update()
    asyncio.run(tb._cmd_model(upd, SimpleNamespace(args=["#1"])))
    assert store.get_pref("private:100", "model:codex") == "gpt-5.5"

    upd, replies = _make_update()
    asyncio.run(tb._cmd_model(upd, SimpleNamespace(args=["2."])))
    assert store.get_pref("private:100", "model:codex") == "gpt-5.4"

    # 4. `/model claude 2` switches provider + picks model #2.
    upd, replies = _make_update()
    asyncio.run(tb._cmd_model(upd, SimpleNamespace(args=["claude", "2"])))
    assert store.get_pref("private:100", "backend") == "claude"
    assert store.get_pref("private:100", "model:claude") == "claude-sonnet-4-6"
    assert "#2" in replies[0]

    # 5. Exact model name stays backward compatible.
    upd, replies = _make_update()
    asyncio.run(tb._cmd_model(upd, SimpleNamespace(args=["claude-opus-4-7"])))
    assert store.get_pref("private:100", "model:claude") == "claude-opus-4-7"
    assert "#" not in replies[0]

    # 6. Out-of-range index and unknown name reject cleanly without mutating pref.
    for bad in ("0", "99"):
        upd, replies = _make_update()
        asyncio.run(tb._cmd_model(upd, SimpleNamespace(args=[bad])))
        assert "編號超出範圍" in replies[0]
        assert store.get_pref("private:100", "model:claude") == "claude-opus-4-7"

    upd, replies = _make_update()
    asyncio.run(tb._cmd_model(upd, SimpleNamespace(args=["no-such-model"])))
    assert "不支援的模型" in replies[0]
    assert "  1. claude-opus-4-7" in replies[0]
    assert store.get_pref("private:100", "model:claude") == "claude-opus-4-7"
