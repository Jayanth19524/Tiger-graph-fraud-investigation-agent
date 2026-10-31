"""demo/queue.py — SQLite-backed submission and investigation queue for the live demo."""
from __future__ import annotations
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "queue.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    amount_usd   REAL    NOT NULL,
    merchant     TEXT    NOT NULL,
    card_last4   TEXT    NOT NULL,
    scenario_id  TEXT    NOT NULL,
    submitted_at REAL    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'queued'
);

CREATE TABLE IF NOT EXISTS investigations (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id       INTEGER NOT NULL REFERENCES submissions(id),
    verdict             TEXT,
    pattern             TEXT,
    exposure_usd        REAL,
    description         TEXT,
    recommended_action  TEXT,
    graph_nodes         TEXT,
    headline            TEXT,
    analyst_decision    TEXT,
    completed_at        REAL
);
"""


@contextmanager
def _conn():
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _conn() as con:
        con.executescript(_SCHEMA)


def enqueue(name: str, amount_usd: float, merchant: str, card_last4: str, scenario_id: str) -> int:
    with _conn() as con:
        cur = con.execute(
            "INSERT INTO submissions (name, amount_usd, merchant, card_last4, scenario_id, submitted_at)"
            " VALUES (?,?,?,?,?,?)",
            (name, amount_usd, merchant, card_last4, scenario_id, time.time()),
        )
        return cur.lastrowid


def next_queued() -> dict | None:
    """Return the oldest queued submission and mark it as 'investigating'. Returns None if empty."""
    with _conn() as con:
        row = con.execute(
            "SELECT * FROM submissions WHERE status='queued' ORDER BY id LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        con.execute("UPDATE submissions SET status='investigating' WHERE id=?", (row["id"],))
        return dict(row)


def complete(submission_id: int, data: dict) -> None:
    with _conn() as con:
        con.execute("UPDATE submissions SET status='done' WHERE id=?", (submission_id,))
        con.execute(
            "INSERT INTO investigations"
            " (submission_id, verdict, pattern, exposure_usd, description,"
            "  recommended_action, graph_nodes, headline, completed_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (
                submission_id,
                data["verdict"],
                data["pattern"],
                data["exposure_usd"],
                data["description"],
                data["recommended_action"],
                json.dumps(data["graph_nodes"]),
                data["headline"],
                time.time(),
            ),
        )


def record_analyst_decision(investigation_id: int, decision: str) -> None:
    with _conn() as con:
        con.execute(
            "UPDATE investigations SET analyst_decision=? WHERE id=?",
            (decision, investigation_id),
        )


def all_submissions() -> list[dict]:
    if not DB_PATH.exists():
        return []
    with _conn() as con:
        return [dict(r) for r in con.execute("SELECT * FROM submissions ORDER BY id DESC").fetchall()]


def all_investigations() -> list[dict]:
    if not DB_PATH.exists():
        return []
    with _conn() as con:
        rows = con.execute(
            "SELECT i.*, s.name, s.amount_usd, s.merchant, s.card_last4"
            " FROM investigations i JOIN submissions s ON s.id = i.submission_id"
            " ORDER BY i.id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def latest_fraud_investigation() -> dict | None:
    """Return the most recent fraud investigation with no analyst decision yet."""
    if not DB_PATH.exists():
        return None
    with _conn() as con:
        row = con.execute(
            "SELECT i.*, s.name, s.amount_usd, s.merchant, s.card_last4"
            " FROM investigations i JOIN submissions s ON s.id = i.submission_id"
            " WHERE i.verdict = 'fraud' AND i.analyst_decision IS NULL"
            " ORDER BY i.id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None
