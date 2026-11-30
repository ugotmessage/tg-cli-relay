import pytest

from tg_cli_relay.session_history import read_history
from tg_cli_relay.session_store import SessionStore


def test_native_history(tmp_path, monkeypatch):
    db = tmp_path / "store.db"
    store = SessionStore(db)
    store.upsert("private:1", "codex", "test-id")
    root = tmp_path / "native"
    root.mkdir()
    (root / "rollout-2026-test-id.jsonl").write_text(
        'one\ntwo\nthree\npassword=secret\n', encoding="utf-8")
    (root / "other.jsonl").write_text("unrelated", encoding="utf-8")
    monkeypatch.setenv("TGR_HISTORY_CODEX_ROOT", str(root))
    result = read_history(db, "private:1", "codex", "test-id", tail=2)
    assert result["source"] == "native_jsonl"
    assert result["records"][0] == "three"
    assert "secret" not in result["records"][1]
    assert result["next_offset"] == 2
    page = read_history(db, "private:1", "codex", "test-id", tail=2, offset=2)
    assert page["records"] == ["one", "two"]
    with pytest.raises(ValueError):
        read_history(db, "private:2", "codex", "test-id")


def test_missing_native_history(tmp_path):
    db = tmp_path / "store.db"
    store = SessionStore(db)
    store.upsert("private:1", "antigravity", "missing-id")
    result = read_history(db, "private:1", "antigravity", "missing-id")
    assert result["source"] == "relay_excerpt"
    assert "warning" in result


def test_agent_discovery_registers_verified_root(tmp_path, monkeypatch):
    from tg_cli_relay.session_history import register_history_root
    monkeypatch.delenv("TGR_HISTORY_ANTIGRAVITY_ROOT", raising=False)
    db = tmp_path / "store.db"
    store = SessionStore(db)
    store.upsert("private:1", "antigravity", "known-id")
    root = tmp_path / "provider"
    root.mkdir()
    session = root / "known-id.jsonl"
    session.write_text('{"session_id":"wrong-id"}\n', encoding="utf-8")
    assert read_history(db, "private:1", "antigravity", "known-id", info=True)["discovery_required"]
    with pytest.raises(ValueError):
        register_history_root(db, "private:1", "antigravity", "known-id", root)
    session.write_text('{"session_id":"known-id","text":"hello"}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        register_history_root(db, "private:2", "antigravity", "known-id", root)
    register_history_root(db, "private:1", "antigravity", "known-id", root)
    result = read_history(db, "private:1", "antigravity", "known-id")
    assert result["source"] == "native_jsonl"
    assert "hello" in result["records"][0]
    # Reuse the discovered location for another registered session.
    store.upsert("private:2", "antigravity", "second-id")
    (root / "second-id.jsonl").write_text('{"session_id":"second-id"}\n', encoding="utf-8")
    assert read_history(db, "private:2", "antigravity", "second-id", info=True)["source"] == "native_jsonl"
