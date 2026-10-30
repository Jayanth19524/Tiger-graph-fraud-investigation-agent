import pytest
import tempfile
from pathlib import Path


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    """Point DB_PATH at a temp file for each test."""
    import demo.queue as q
    monkeypatch.setattr(q, "DB_PATH", tmp_path / "test.db")
    q.init_db()
    yield


def test_init_db_creates_tables(tmp_path, monkeypatch):
    import demo.queue as q
    import sqlite3
    con = sqlite3.connect(q.DB_PATH)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "submissions" in tables
    assert "investigations" in tables
    con.close()


def test_enqueue_returns_id():
    import demo.queue as q
    row_id = q.enqueue("Alice", 100.0, "Crypto Exchange", "4242", "burst")
    assert isinstance(row_id, int)
    assert row_id > 0


def test_all_submissions_returns_enqueued():
    import demo.queue as q
    q.enqueue("Alice", 100.0, "Crypto Exchange", "4242", "burst")
    rows = q.all_submissions()
    assert len(rows) == 1
    assert rows[0]["name"] == "Alice"


def test_next_queued_returns_first_and_marks_investigating():
    import demo.queue as q
    q.enqueue("Alice", 100.0, "Crypto", "1111", "burst")
    q.enqueue("Bob", 200.0, "ATM", "2222", "money_mule")
    row = q.next_queued()
    assert row["name"] == "Alice"
    assert row["status"] == "queued"
    rows = q.all_submissions()
    alice = next(r for r in rows if r["name"] == "Alice")
    assert alice["status"] == "investigating"


def test_next_queued_returns_none_when_empty():
    import demo.queue as q
    assert q.next_queued() is None


def test_complete_writes_investigation():
    import demo.queue as q
    sub_id = q.enqueue("Alice", 100.0, "Crypto", "4242", "burst")
    q.complete(sub_id, {
        "verdict": "fraud",
        "pattern": "burst",
        "exposure_usd": 8900.0,
        "description": "test",
        "graph_nodes": ["C05061-K1"],
        "recommended_action": "FILE_SAR",
        "headline": "Alice's transaction — Burst",
    })
    invs = q.all_investigations()
    assert len(invs) == 1
    assert invs[0]["verdict"] == "fraud"


def test_latest_fraud_investigation_returns_unactioned():
    import demo.queue as q
    sub_id = q.enqueue("Alice", 100.0, "Crypto", "4242", "burst")
    q.complete(sub_id, {
        "verdict": "fraud", "pattern": "burst", "exposure_usd": 8900.0,
        "description": "d", "graph_nodes": [], "recommended_action": "FILE_SAR",
        "headline": "Alice — Burst",
    })
    pending = q.latest_fraud_investigation()
    assert pending is not None
    assert pending["verdict"] == "fraud"
    assert pending["analyst_decision"] is None


def test_record_analyst_decision_clears_pending():
    import demo.queue as q
    sub_id = q.enqueue("Alice", 100.0, "Crypto", "4242", "burst")
    q.complete(sub_id, {
        "verdict": "fraud", "pattern": "burst", "exposure_usd": 8900.0,
        "description": "d", "graph_nodes": [], "recommended_action": "FILE_SAR",
        "headline": "Alice — Burst",
    })
    pending = q.latest_fraud_investigation()
    q.record_analyst_decision(pending["id"], "BLOCK")
    assert q.latest_fraud_investigation() is None


def test_all_submissions_returns_empty_list_when_db_missing(tmp_path, monkeypatch):
    import demo.queue as q
    monkeypatch.setattr(q, "DB_PATH", tmp_path / "nonexistent.db")
    assert q.all_submissions() == []
