# Live Fraud Detection Demo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a hackathon demo where audience members scan a QR code, submit a "fraudster" transaction on their phone, and watch a 3-panel Mission Control dashboard react live — agent reasoning, graph visualization, and analyst inbox.

**Architecture:** A FastAPI server (port 8502) receives audience form submissions, maps them to pre-crafted fraud scenarios, and writes to a SQLite queue. A background worker reads the queue and simulates agent investigation. A Streamlit Mission Control page (port 8501) polls the queue every 2 seconds and renders the live feed, investigation details, pyvis graph, and analyst inbox.

**Tech Stack:** FastAPI, uvicorn, qrcode, pyvis, Streamlit (existing), SQLite (stdlib), uv

---

## File Map

| Path | Action | Responsibility |
|---|---|---|
| `demo/__init__.py` | Create | Package marker |
| `demo/scenarios.py` | Create | 5 pre-crafted fraud scenario definitions + picker |
| `demo/queue.py` | Create | SQLite-backed submission + investigation queue |
| `demo/injector.py` | Create | FastAPI form server (GET / + POST /submit + GET /qr) |
| `demo/agent_worker.py` | Create | Background loop: polls queue, runs investigation, writes result |
| `ui/demo_dashboard.py` | Create | Mission Control Streamlit page (3 panels + analyst inbox) |
| `ui/app.py` | Modify | Add "Demo" page to sidebar navigation |
| `Makefile` | Modify | Add `make demo` target |
| `tests/unit/test_demo_scenarios.py` | Create | Unit tests for scenario picker + personalise |
| `tests/unit/test_demo_queue.py` | Create | Unit tests for queue operations |

---

## Task 1: Scenario definitions

**Files:**
- Create: `demo/__init__.py`
- Create: `demo/scenarios.py`
- Test: `tests/unit/test_demo_scenarios.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_demo_scenarios.py`:

```python
import pytest
from demo.scenarios import pick_scenario, personalise, SCENARIOS


def test_scenarios_not_empty():
    assert len(SCENARIOS) == 5


def test_pick_crypto_high_amount_returns_burst():
    s = pick_scenario("Crypto Exchange", 1000.0)
    assert s.id == "burst"


def test_pick_crypto_low_amount_returns_device_ring():
    s = pick_scenario("Crypto Exchange", 100.0)
    assert s.id == "device_ring"


def test_pick_wire_returns_identity_theft():
    s = pick_scenario("Wire Transfer", 500.0)
    assert s.id == "identity_theft"


def test_pick_atm_returns_money_mule():
    s = pick_scenario("ATM Withdrawal", 50.0)
    assert s.id == "money_mule"


def test_pick_high_amount_non_crypto_returns_burst():
    s = pick_scenario("Amazon", 600.0)
    assert s.id == "burst"


def test_pick_normal_purchase_returns_legitimate():
    s = pick_scenario("Gas Station", 42.0)
    assert s.id == "legitimate"


def test_personalise_returns_required_keys():
    s = pick_scenario("Crypto Exchange", 1000.0)
    result = personalise(s, "Alice", 1000.0, "4242")
    required = {"scenario_id", "display_name", "amount_usd", "card_display",
                "pattern", "verdict", "exposure_usd", "description",
                "graph_nodes", "recommended_action", "headline"}
    assert required.issubset(result.keys())


def test_personalise_embeds_name_in_headline():
    s = pick_scenario("Wire Transfer", 200.0)
    result = personalise(s, "Bob", 200.0, "1234")
    assert "Bob" in result["headline"]


def test_personalise_masks_card():
    s = pick_scenario("Gas Station", 10.0)
    result = personalise(s, "Charlie", 10.0, "9999")
    assert "****9999" in result["card_display"]


def test_all_scenarios_have_graph_nodes():
    for s in SCENARIOS:
        assert len(s.graph_nodes) > 0


def test_fraud_scenarios_have_nonzero_exposure():
    for s in SCENARIOS:
        if s.verdict == "fraud":
            assert s.exposure_usd > 0
```

- [ ] **Step 2: Run to confirm they fail**

```bash
uv run pytest tests/unit/test_demo_scenarios.py -v 2>&1 | head -20
```

Expected: `ModuleNotFoundError: No module named 'demo'`

- [ ] **Step 3: Create `demo/__init__.py`**

```python
```

(empty file)

- [ ] **Step 4: Create `demo/scenarios.py`**

```python
"""demo/scenarios.py — pre-crafted fraud scenarios for the live demo.

Each scenario is drawn from an existing HHG case. pick_scenario maps
the audience's merchant + amount to a deterministic scenario so the
demo always produces interesting results.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Scenario:
    id: str
    name: str
    pattern: str
    verdict: str            # "fraud" | "legitimate"
    exposure_usd: float
    case_source: str
    description: str
    graph_nodes: list[str]
    recommended_action: str  # "BLOCK" | "FILE_SAR" | "CLOSE_NO_FRAUD"


SCENARIOS: list[Scenario] = [
    Scenario(
        id="burst",
        name="Rapid Burst Fraud",
        pattern="undocumented_burst",
        verdict="fraud",
        exposure_usd=8_900.0,
        case_source="HHG-006",
        description="4 rapid high-value transactions across crypto and wire in 18 minutes. Classic burst pattern — velocity far exceeds this customer's historical baseline.",
        graph_nodes=["C05061-K1", "C05061-K2", "DEV-4421", "TX-3660108"],
        recommended_action="FILE_SAR",
    ),
    Scenario(
        id="device_ring",
        name="Anonymous Proxy Device Ring",
        pattern="device_takeover",
        verdict="fraud",
        exposure_usd=12_400.0,
        case_source="HHG-014",
        description="Multiple cards sharing an anonymous-proxy device profile. Coordinated ring: 3 customers, 5 cards, 1 device fingerprint.",
        graph_nodes=["C06220-K1", "C13487-K2", "DEV-7734", "DEV-7735", "TX-3660127"],
        recommended_action="FILE_SAR",
    ),
    Scenario(
        id="identity_theft",
        name="New Account Fraud",
        pattern="identity_theft",
        verdict="fraud",
        exposure_usd=3_200.0,
        case_source="HHG-003",
        description="First purchase on a newly opened account. Billing address mismatches identity record. Device seen on two other flagged accounts this month.",
        graph_nodes=["C02341-K1", "DEV-1102", "TX-2940012"],
        recommended_action="BLOCK",
    ),
    Scenario(
        id="money_mule",
        name="Money Mule Relay",
        pattern="money_mule",
        verdict="fraud",
        exposure_usd=1_800.0,
        case_source="HHG-008",
        description="Low-value ATM withdrawals repeated across 3 cards at the same terminal cluster over 6 hours. Classic relay pattern; funds moving upstream.",
        graph_nodes=["C08871-K1", "C08871-K2", "ATM-0043", "TX-2810045"],
        recommended_action="BLOCK",
    ),
    Scenario(
        id="legitimate",
        name="Normal Purchase",
        pattern="none",
        verdict="legitimate",
        exposure_usd=0.0,
        case_source="HHG-002",
        description="Transaction profile matches this customer's historical behaviour. Amount, merchant category, device, and location all within expected range. Risk score nominal.",
        graph_nodes=["C01234-K1", "TX-1200001"],
        recommended_action="CLOSE_NO_FRAUD",
    ),
]


def pick_scenario(merchant: str, amount_usd: float) -> Scenario:
    """Deterministically pick a scenario from merchant + amount.

    Rules (applied in order):
      'crypto' in merchant  → burst (amount >= 500) or device_ring (amount < 500)
      'wire'   in merchant  → identity_theft
      'atm'    in merchant  → money_mule
      amount > 500          → burst
      else                  → legitimate
    """
    m = merchant.lower()
    if "crypto" in m:
        return SCENARIOS[0] if amount_usd >= 500 else SCENARIOS[1]
    if "wire" in m:
        return SCENARIOS[2]
    if "atm" in m:
        return SCENARIOS[3]
    if amount_usd > 500:
        return SCENARIOS[0]
    return SCENARIOS[4]


def personalise(scenario: Scenario, name: str, amount: float, card_last4: str) -> dict:
    """Return display-ready dict with the audience member's details woven in."""
    return {
        "scenario_id": scenario.id,
        "display_name": name,
        "amount_usd": amount,
        "card_display": f"****-****-****-{card_last4}",
        "pattern": scenario.pattern,
        "verdict": scenario.verdict,
        "exposure_usd": scenario.exposure_usd,
        "description": scenario.description,
        "graph_nodes": scenario.graph_nodes,
        "recommended_action": scenario.recommended_action,
        "headline": f"{name}'s transaction on card ****{card_last4} — {scenario.name}",
    }
```

- [ ] **Step 5: Run tests — expect all pass**

```bash
uv run pytest tests/unit/test_demo_scenarios.py -v
```

Expected: `11 passed`

- [ ] **Step 6: Commit**

```bash
git add demo/__init__.py demo/scenarios.py tests/unit/test_demo_scenarios.py
git commit -m "feat(demo): add scenario definitions and picker"
```

---

## Task 2: SQLite queue

**Files:**
- Create: `demo/queue.py`
- Test: `tests/unit/test_demo_queue.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/test_demo_queue.py`:

```python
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
```

- [ ] **Step 2: Run to confirm they fail**

```bash
uv run pytest tests/unit/test_demo_queue.py -v 2>&1 | head -20
```

Expected: `ModuleNotFoundError` or `ImportError`

- [ ] **Step 3: Create `demo/queue.py`**

```python
"""demo/queue.py — SQLite-backed submission and investigation queue for the live demo."""
from __future__ import annotations
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path("demo/queue.db")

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
```

- [ ] **Step 4: Run tests — expect all pass**

```bash
uv run pytest tests/unit/test_demo_queue.py -v
```

Expected: `10 passed`

- [ ] **Step 5: Commit**

```bash
git add demo/queue.py tests/unit/test_demo_queue.py
git commit -m "feat(demo): add SQLite queue for submissions and investigations"
```

---

## Task 3: FastAPI form server

**Files:**
- Create: `demo/injector.py`

No unit test for the FastAPI routes (they require HTTP transport); manual verification in Step 4.

- [ ] **Step 1: Install dependencies**

```bash
uv add fastapi uvicorn qrcode pillow
```

Expected: packages added to `pyproject.toml` and `.venv`

- [ ] **Step 2: Create `demo/injector.py`**

```python
"""demo/injector.py — FastAPI server for the audience submission form.

Routes:
  GET /        — mobile-optimised "be the fraudster" HTML form
  POST /submit — receives form, maps to scenario, enqueues, returns success page
  GET /qr      — PNG QR code pointing to this server's submission URL
"""
from __future__ import annotations
import io
import os

import qrcode
from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse, StreamingResponse

from demo.scenarios import pick_scenario
from demo import queue as q

app = FastAPI()

_FORM_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Be the Fraudster</title>
  <style>
    *{{box-sizing:border-box}}
    body{{font-family:system-ui,sans-serif;background:#0d1117;color:#c9d1d9;
         max-width:440px;margin:0 auto;padding:28px 16px}}
    h1{{color:#f85149;font-size:1.5rem;margin:0 0 4px}}
    .sub{{color:#8b949e;font-size:.9rem;margin:0 0 24px}}
    label{{display:block;font-size:.8rem;color:#8b949e;margin-bottom:4px;margin-top:12px}}
    input,select{{width:100%;padding:10px 12px;border-radius:6px;
                  border:1px solid #30363d;background:#161b22;color:#c9d1d9;
                  font-size:1rem}}
    button{{width:100%;margin-top:20px;padding:13px;background:#f85149;color:#fff;
            border:none;border-radius:6px;font-size:1.05rem;font-weight:700;cursor:pointer}}
    button:active{{background:#da3633}}
  </style>
</head>
<body>
  <h1>🕵️ Be the Fraudster</h1>
  <p class="sub">Submit a suspicious transaction and watch the AI agent catch you on the big screen.</p>
  <form method="POST" action="/submit">
    <label>Your name (shown on screen)</label>
    <input type="text" name="name" placeholder="e.g. Alex" required maxlength="30">
    <label>Amount (USD)</label>
    <input type="number" name="amount" placeholder="e.g. 8400" min="1" max="99999" required>
    <label>Merchant</label>
    <select name="merchant">
      <option value="Crypto Exchange">Crypto Exchange 🪙</option>
      <option value="Wire Transfer">Wire Transfer 🏦</option>
      <option value="ATM Withdrawal">ATM Withdrawal 💵</option>
      <option value="Amazon">Amazon 📦</option>
      <option value="Gas Station">Gas Station ⛽</option>
    </select>
    <label>Fake card — last 4 digits</label>
    <input type="text" name="card_last4" placeholder="e.g. 4242"
           maxlength="4" pattern="[0-9]{4}" inputmode="numeric" required>
    <button type="submit">🚨 Send transaction</button>
  </form>
</body>
</html>"""

_SUCCESS_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Transaction sent!</title>
  <style>
    body{{font-family:system-ui,sans-serif;background:#0d1117;color:#c9d1d9;
         text-align:center;padding:60px 16px}}
    .icon{{font-size:3.5rem;margin-bottom:12px}}
    h1{{color:#3fb950}}
    p{{color:#8b949e}}
  </style>
</head>
<body>
  <div class="icon">✅</div>
  <h1>Transaction sent!</h1>
  <p>Watch the big screen — the agent is on the case.</p>
</body>
</html>"""


@app.on_event("startup")
def startup():
    q.init_db()


@app.get("/", response_class=HTMLResponse)
def form():
    return _FORM_HTML


@app.post("/submit", response_class=HTMLResponse)
def submit(
    name: str = Form(...),
    amount: float = Form(...),
    merchant: str = Form(...),
    card_last4: str = Form(...),
):
    scenario = pick_scenario(merchant, amount)
    q.enqueue(name.strip(), amount, merchant, card_last4.strip(), scenario.id)
    return _SUCCESS_HTML


@app.get("/qr")
def qr_image():
    """Return a PNG QR code for the submission form URL (auto-detects local IP)."""
    import socket
    try:
        ip = socket.gethostbyname(socket.gethostname())
    except Exception:
        ip = "localhost"
    url = f"http://{ip}:8502"
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/png")
```

- [ ] **Step 3: Smoke-test the server**

```bash
uv run uvicorn demo.injector:app --port 8502 &
sleep 2
curl -s http://localhost:8502/ | grep "Be the Fraudster"
# Expected: line containing "Be the Fraudster"
kill %1
```

- [ ] **Step 4: Commit**

```bash
git add demo/injector.py
git commit -m "feat(demo): add FastAPI audience submission form"
```

---

## Task 4: Agent worker

**Files:**
- Create: `demo/agent_worker.py`

- [ ] **Step 1: Create `demo/agent_worker.py`**

```python
"""demo/agent_worker.py — background worker: polls the queue and runs investigations.

The worker uses the pre-crafted scenario data directly (no live Claude call)
to guarantee demo reliability. The 4-second sleep simulates agent think time
and makes the dashboard reasoning panel feel live.

Run: uv run python -m demo.agent_worker
"""
from __future__ import annotations
import logging
import time

from demo import queue as q
from demo.scenarios import SCENARIOS

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s")

POLL_INTERVAL_S = 1.0
THINK_TIME_S = 4.0   # simulated agent investigation time


def _scenario_by_id(scenario_id: str):
    for s in SCENARIOS:
        if s.id == scenario_id:
            return s
    return SCENARIOS[-1]  # fallback: legitimate


def process(submission: dict) -> None:
    log.info("investigating submission %d from %s (%s $%.0f)",
             submission["id"], submission["name"],
             submission["merchant"], submission["amount_usd"])
    scenario = _scenario_by_id(submission["scenario_id"])
    time.sleep(THINK_TIME_S)
    data = {
        "verdict": scenario.verdict,
        "pattern": scenario.pattern,
        "exposure_usd": scenario.exposure_usd,
        "description": scenario.description,
        "graph_nodes": scenario.graph_nodes,
        "recommended_action": scenario.recommended_action,
        "headline": (
            f"{submission['name']}'s transaction on card "
            f"****{submission['card_last4']} — {scenario.name}"
        ),
    }
    q.complete(submission["id"], data)
    log.info("completed: %s / %s", scenario.verdict, scenario.pattern)


def run() -> None:
    log.info("agent worker started — polling every %.1fs", POLL_INTERVAL_S)
    q.init_db()
    while True:
        submission = q.next_queued()
        if submission:
            process(submission)
        else:
            time.sleep(POLL_INTERVAL_S)


if __name__ == "__main__":
    run()
```

- [ ] **Step 2: Smoke-test the worker**

In one terminal:
```bash
uv run python -m demo.agent_worker &
```

In another:
```bash
uv run python -c "
from demo import queue as q
q.init_db()
q.enqueue('TestUser', 500.0, 'Crypto Exchange', '9999', 'burst')
print('enqueued')
import time; time.sleep(6)
print(q.all_investigations())
"
```

Expected: after ~5 seconds, prints a list with one investigation dict where `verdict == 'fraud'`.

```bash
kill %1
```

- [ ] **Step 3: Commit**

```bash
git add demo/agent_worker.py
git commit -m "feat(demo): add background agent worker"
```

---

## Task 5: Mission Control dashboard

**Files:**
- Create: `ui/demo_dashboard.py`

- [ ] **Step 1: Install pyvis**

```bash
uv add pyvis
```

- [ ] **Step 2: Create `ui/demo_dashboard.py`**

```python
"""ui/demo_dashboard.py — Mission Control: 3-panel live fraud demo dashboard."""
from __future__ import annotations
import json
import sys
import time
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))

from demo import queue as q


# ── helpers ──────────────────────────────────────────────────────────────────

def _status_badge(status: str) -> str:
    return {"queued": "🟡", "investigating": "🔵 Investigating...", "done": "✅"}.get(status, status)


def _verdict_color(verdict: str | None) -> str:
    if verdict == "fraud":
        return "#f85149"
    if verdict == "legitimate":
        return "#3fb950"
    return "#8b949e"


def _render_graph_html(graph_nodes: list[str]) -> str:
    try:
        from pyvis.network import Network
    except ImportError:
        return "<p style='color:#8b949e;padding:8px'>Install pyvis: uv add pyvis</p>"

    net = Network(height="280px", width="100%", bgcolor="#0d1117", font_color="#c9d1d9")
    net.toggle_physics(True)
    colors = {"C": "#58a6ff", "DEV": "#f0883e", "TX": "#8b949e", "ATM": "#bc8cff"}
    for node_id in graph_nodes:
        prefix = node_id.split("-")[0]
        net.add_node(node_id, label=node_id[:10], color=colors.get(prefix, "#8b949e"), size=18)
    for node_id in graph_nodes:
        if node_id.startswith(("TX", "ATM")):
            for other in graph_nodes:
                if other.startswith("C"):
                    net.add_edge(other, node_id, color="#30363d")
        if node_id.startswith("DEV"):
            for other in graph_nodes:
                if other.startswith("C"):
                    net.add_edge(other, node_id, color="#f0883e", width=2)
    return net.generate_html()


# ── page ─────────────────────────────────────────────────────────────────────

def show():
    st.set_page_config(
        page_title="Fraud Demo — Mission Control",
        layout="wide",
        page_icon="🚨",
    )
    st.markdown(
        "<style>.stApp{background:#0d1117}.block-container{padding-top:.5rem}</style>",
        unsafe_allow_html=True,
    )
    st.markdown("### 🔴 LIVE — Fraud Investigation Mission Control")

    submissions = q.all_submissions()
    investigations = q.all_investigations()
    inv_by_sub = {inv["submission_id"]: inv for inv in investigations}
    active_sub = next((s for s in submissions if s["status"] == "investigating"), None)
    latest_inv = investigations[0] if investigations else None

    col1, col2, col3 = st.columns([1, 1.2, 1])

    # ── Panel 1: Live transaction feed ────────────────────────────────────────
    with col1:
        st.markdown("**📡 Live Transactions**")
        if not submissions:
            st.caption("Waiting for the first submission…")
        for sub in submissions[:12]:
            inv = inv_by_sub.get(sub["id"])
            verdict_html = ""
            if inv:
                color = _verdict_color(inv["verdict"])
                label = inv["verdict"].upper() if inv["verdict"] else ""
                verdict_html = f"<span style='color:{color};font-size:10px;font-weight:bold'>{label}</span>"
            badge = _status_badge(sub["status"])
            st.markdown(
                f"<div style='background:#161b22;border-radius:6px;padding:8px 10px;margin-bottom:5px'>"
                f"<b style='color:#f0f6fc'>{sub['name']}</b>&nbsp;"
                f"<span style='color:#8b949e;font-size:11px'>${sub['amount_usd']:.0f} · {sub['merchant']}</span><br>"
                f"<span style='color:#8b949e;font-size:10px'>****{sub['card_last4']}</span>&nbsp;"
                f"{badge}&nbsp;{verdict_html}"
                f"</div>",
                unsafe_allow_html=True,
            )

    # ── Panel 2: Agent investigation ──────────────────────────────────────────
    with col2:
        st.markdown("**🤖 Agent Investigation**")
        if active_sub:
            st.info(f"Investigating **{active_sub['name']}**'s transaction…")
        elif latest_inv:
            color = _verdict_color(latest_inv["verdict"])
            verdict_label = "🚨 FRAUD DETECTED" if latest_inv["verdict"] == "fraud" else "✅ LEGITIMATE"
            st.markdown(
                f"<div style='background:#161b22;border-radius:8px;padding:14px'>"
                f"<div style='color:{color};font-weight:bold;font-size:1.1rem'>{verdict_label}</div>"
                f"<div style='color:#8b949e;font-size:12px;margin-top:4px'>{latest_inv['headline']}</div>"
                f"<hr style='border-color:#30363d;margin:8px 0'>"
                f"<div style='color:#c9d1d9;font-size:13px'>{latest_inv['description']}</div>"
                f"<div style='margin-top:8px;color:#8b949e;font-size:11px'>"
                f"Pattern: <b style='color:#f0883e'>{latest_inv['pattern']}</b> &nbsp;·&nbsp; "
                f"Exposure: <b style='color:#f85149'>${latest_inv['exposure_usd']:,.0f}</b>"
                f"</div></div>",
                unsafe_allow_html=True,
            )
        else:
            st.caption("No investigations yet.")

    # ── Panel 3: Graph ────────────────────────────────────────────────────────
    with col3:
        st.markdown("**⬡ Graph**")
        if latest_inv:
            raw = latest_inv.get("graph_nodes", "[]")
            nodes = json.loads(raw) if isinstance(raw, str) else raw
            html = _render_graph_html(nodes)
            st.components.v1.html(html, height=290, scrolling=False)
        else:
            st.caption("Graph appears here when investigation starts.")

    # ── Analyst inbox ─────────────────────────────────────────────────────────
    pending = q.latest_fraud_investigation()
    if pending:
        st.markdown("---")
        st.markdown(
            f"<div style='background:#1c0a0a;border:2px solid #f85149;"
            f"border-radius:8px;padding:16px;margin-bottom:12px'>"
            f"<div style='color:#f85149;font-size:1.15rem;font-weight:bold'>"
            f"🚨 ANALYST ALERT — Action Required</div>"
            f"<div style='color:#f0f6fc;margin-top:6px'>{pending['headline']}</div>"
            f"<div style='color:#8b949e;font-size:12px;margin-top:4px'>"
            f"Pattern: <b>{pending['pattern']}</b> &nbsp;·&nbsp; "
            f"Exposure: <b style='color:#f85149'>${pending['exposure_usd']:,.0f}</b>"
            f"</div></div>",
            unsafe_allow_html=True,
        )
        ca, cb, cc = st.columns(3)
        with ca:
            if st.button("🚫 BLOCK CARD", type="primary", use_container_width=True):
                q.record_analyst_decision(pending["id"], "BLOCK")
                st.success("Card blocked.")
                st.rerun()
        with cb:
            if st.button("📋 FILE SAR", use_container_width=True):
                q.record_analyst_decision(pending["id"], "FILE_SAR")
                st.success("SAR filed.")
                st.rerun()
        with cc:
            if st.button("✅ Close — No Fraud", use_container_width=True):
                q.record_analyst_decision(pending["id"], "CLOSE_NO_FRAUD")
                st.success("Case closed.")
                st.rerun()

    time.sleep(2)
    st.rerun()


if __name__ == "__main__":
    show()
```

- [ ] **Step 3: Smoke-test the dashboard (with empty queue)**

```bash
uv run streamlit run ui/demo_dashboard.py --server.port 8503 --server.headless true &
sleep 4
curl -s http://localhost:8503/_stcore/health
# Expected: "ok"
kill %1
```

- [ ] **Step 4: Commit**

```bash
git add ui/demo_dashboard.py
git commit -m "feat(demo): add Mission Control Streamlit dashboard"
```

---

## Task 6: Wire into existing UI navigation

**Files:**
- Modify: `ui/app.py`

- [ ] **Step 1: Read the current navigation in `ui/app.py`**

Open `ui/app.py` and find the `st.sidebar` page selection block (look for `st.sidebar.radio` or `st.Page` / `st.navigation`).

- [ ] **Step 2: Add demo page to navigation**

Find the page list in `ui/app.py`. It will look something like:

```python
page = st.sidebar.radio("Page", ["Queue", "Case", "Approvals", "Graph", "Runs"])
```

Add `"Demo"` to the list:

```python
page = st.sidebar.radio("Page", ["Queue", "Case", "Approvals", "Graph", "Runs", "Demo"])
```

Then find the `if page == ...` block that renders each page and add:

```python
elif page == "Demo":
    from ui.demo_dashboard import show
    show()
```

- [ ] **Step 3: Verify the app still starts**

```bash
RUN_MODE=mock uv run streamlit run ui/app.py --server.port 8501 --server.headless true &
sleep 5
curl -s http://localhost:8501/_stcore/health
# Expected: "ok"
kill %1
```

- [ ] **Step 4: Commit**

```bash
git add ui/app.py
git commit -m "feat(demo): add Demo page to main Streamlit navigation"
```

---

## Task 7: `make demo` target + QR printout

**Files:**
- Modify: `Makefile`

- [ ] **Step 1: Add the `demo` target to the Makefile**

Find the `##@ UI and demo` section in the Makefile (around line 313) and add the `demo` target after `mock-run`:

```makefile
demo: ## live fraud demo: form server on :8502 + agent worker + Mission Control on :8501
	@$(SAY) banner "demo" "form → http://localhost:8502   mission control → http://localhost:8501"
	uv run uvicorn demo.injector:app --host 0.0.0.0 --port 8502 --log-level warning &
	uv run python -m demo.agent_worker &
	@$(PY) -c "\
import socket, qrcode; \
ip = socket.gethostbyname(socket.gethostname()); \
qr = qrcode.QRCode(border=1); \
qr.add_data(f'http://{ip}:8502'); \
qr.print_ascii(tty=True); \
print(f'  audience URL: http://{ip}:8502')" 2>/dev/null || true
	uv run streamlit run ui/demo_dashboard.py --server.port 8501 --server.headless true
```

Also add `demo` to the `.PHONY` list at the top of the Makefile. Find the line:

```makefile
.PHONY: help status install env db features cms facts chunks ids load algos install-queries describe \
```

Add `demo` to that line.

- [ ] **Step 2: Test `make demo` starts cleanly**

```bash
make demo &
sleep 6
curl -s http://localhost:8501/_stcore/health && echo "dashboard ok"
curl -s http://localhost:8502/ | grep "Be the Fraudster" && echo "form ok"
kill %1
```

Expected:
```
ok
dashboard ok
Be the Fraudster
form ok
```

- [ ] **Step 3: Commit**

```bash
git add Makefile
git commit -m "feat(demo): add make demo target"
```

---

## Task 8: End-to-end demo run

- [ ] **Step 1: Run the full stack**

```bash
make demo
```

- [ ] **Step 2: Open Mission Control on the projected screen**

Navigate to http://localhost:8501 and select "Demo" in the sidebar.

- [ ] **Step 3: Send a test submission**

Open http://localhost:8502 in a browser. Fill in:
- Name: `TestUser`
- Amount: `8400`
- Merchant: `Crypto Exchange`
- Card last 4: `4242`

Submit.

- [ ] **Step 4: Verify the dashboard reacts**

Within 6 seconds:
- Panel 1 shows `TestUser · $8400 · Crypto Exchange` with status `🔵 Investigating...` then `✅`
- Panel 2 shows `🚨 FRAUD DETECTED` with the burst scenario description
- Panel 3 shows a pyvis graph with 4 nodes (C05061-K1, C05061-K2, DEV-4421, TX-3660108)
- Analyst inbox slides in with `BLOCK CARD` / `FILE SAR` buttons

- [ ] **Step 5: Click `FILE SAR` and verify the inbox clears**

- [ ] **Step 6: Send a legitimate submission**

- Name: `LegitUser`
- Amount: `30`
- Merchant: `Gas Station`
- Card last 4: `1111`

Verify: Panel 1 shows green `LEGITIMATE`, no analyst inbox fires.

- [ ] **Step 7: Commit any final fixes, then tag**

```bash
git add -p
git commit -m "feat(demo): end-to-end verified"
```
