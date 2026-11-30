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
