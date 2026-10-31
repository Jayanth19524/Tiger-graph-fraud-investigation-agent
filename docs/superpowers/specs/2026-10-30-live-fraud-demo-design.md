# Live Fraud Detection Demo — Design Spec

**Date:** 2026-10-30
**Context:** Hackathon / competition demo (3–5 min, judges watching)
**Goal:** Audience scans a QR code, submits a "fraudster" transaction, the agent investigates it live on screen, and the analyst inbox lights up with an alert.

---

## Overview

A fully live audience-participation fraud demo built on top of the existing TigerGraph agent. Audience members scan a QR code on their phone, fill in a "be the fraudster" form (name, amount, merchant, fake card number), and watch the Mission Control dashboard react in real time. The agent investigates their transaction, reasons out loud on screen, lights up the graph panel, and fires an alert to the analyst inbox when it detects fraud.

The demo runs reliably on stage because each audience submission is secretly mapped to a pre-crafted fraud scenario drawn from the existing 20 case answers — the agent always finds something interesting. The audience member's name and details appear on screen, making it personal and dramatic.

---

## Architecture

```
Audience phone
  └── QR code → http://localhost:8502/submit
        └── FastAPI (demo/injector.py)
              └── scenario mapper (demo/scenarios.py)
                    └── SQLite queue (demo/queue.db)
                          └── Agent worker (demo/agent_worker.py)
                                ├── phase_machine.py  [claude-agent-sdk, mock mode]
                                ├── hhgoa_engine.duckdb  [pre-built, no raw CSVs needed]
                                └── reasoning stream → demo/stream.jsonl
                                      └── Streamlit Mission Control (ui/demo_dashboard.py)
                                            ├── Panel 1: Live transaction feed
                                            ├── Panel 2: Agent reasoning stream
                                            ├── Panel 3: Graph visualization (pyvis)
                                            └── Analyst inbox (BLOCK / FILE SAR buttons)
```

---

## Components

### 1. `demo/injector.py` — FastAPI submission server

Serves two routes:
- `GET /` — the audience QR landing page (mobile-optimised HTML form)
- `POST /submit` — receives the form, maps to a scenario, writes to the queue

The form fields:
- **Your name** (shown on screen when their transaction fires)
- **Amount** (USD, free text)
- **Merchant** (dropdown: Amazon / Crypto Exchange / Wire Transfer / ATM / Gas Station)
- **Fake card number** (last 4 digits, just for personalisation)

Runs on port 8502. The QR code encodes the local network IP so audience phones can reach it.

### 2. `demo/scenarios.py` — Scenario mapper

Five pre-crafted fraud scenarios drawn from existing `cases/HHG-*.json` answers:

| Scenario | Pattern | Source case | Trigger |
|---|---|---|---|
| Burst fraud | 4 rapid high-value transactions | HHG-006 | amount > $500 or merchant = Crypto |
| Device ring | Multiple cards, shared device | HHG-014 | merchant = Crypto Exchange |
| Identity theft | New account, first purchase fraud | HHG-003 | any Wire Transfer |
| Money mule | Low-value relay pattern | HHG-008 | amount < $100 + ATM |
| Legitimate | Normal purchase, no fraud | HHG-002 | everything else |

The mapper picks a scenario based on the audience's merchant and amount. Their name and card digits are woven into the scenario text so it appears personal on screen.

### 3. `demo/queue.py` — Transaction queue

SQLite-backed queue (`demo/queue.db`) with two tables:
- `submissions` — raw form data (name, amount, merchant, card, timestamp, scenario_id)
- `investigations` — agent results (case_id, verdict, pattern, reasoning_path, status)

The Streamlit dashboard polls `submissions` for the live feed and `investigations` for results. No websockets needed — Streamlit's `st.rerun` with a short interval handles live updates.

### 4. `demo/agent_worker.py` — Background agent runner

A loop that:
1. Polls `submissions` for unprocessed rows
2. Constructs a case pack entry from the scenario
3. Calls `agent.bench` in mock mode (DuckDB facts, `claude-agent-sdk` backend)
4. Streams reasoning tokens to `demo/stream.jsonl` (one JSON line per agent message)
5. Writes the result to `investigations`

Runs as a background process alongside the two Streamlit/FastAPI servers.

### 5. `ui/demo_dashboard.py` — Mission Control Streamlit page

New Streamlit page (added to the existing `ui/app.py` navigation) with a 3-column layout:

**Panel 1 — Live Transaction Feed**
- Scrolling list of audience submissions
- Each row: avatar initial + name + amount + merchant + status badge
- Fraud rows highlight red, legit rows green, investigating rows pulse yellow
- Auto-refreshes every 2 seconds

**Panel 2 — Agent Reasoning Stream**
- Shows the current investigation's live token stream from `demo/stream.jsonl`
- Monospace font, scrolls as new lines arrive
- Phase labels (P0 INTAKE, P3 GRAPH QUERY, P7 VERDICT) shown as section dividers
- Tool calls shown as collapsible blocks

**Panel 3 — Graph Visualization**
- pyvis network rendered as an iframe
- Pre-built subgraph from the matched scenario (cards, transactions, shared device nodes)
- Nodes animate in as the agent visits them (agent writes visited node IDs to a file; dashboard highlights them)
- Colour coding: red = fraud node, blue = card, grey = transaction, orange = device

**Analyst Inbox**
- Hidden until the agent fires a fraud verdict
- Slides in from the right with a red border
- Shows: case ID, audience member's name, verdict, pattern, exposure, recommended action
- Two buttons: `BLOCK CARD` and `FILE SAR`
- Clicking either writes the decision to `investigations` and shows a green confirmation

---

## What Already Exists (No Rebuild Needed)

| Component | Status |
|---|---|
| `agent/phase_machine.py` | Ready — runs in mock mode |
| `agent/bench.py` | Ready — `--mock --llm-backend cli` |
| `data/hhgoa_engine.duckdb` | Ready — 50MB, pre-built Round 1 facts |
| `cases/HHG-*.json` | Ready — 20 cases to draw scenarios from |
| `ui/app.py` | Ready — just add a new page |
| `policy/fraud_policy.yaml` | Ready |

---

## What to Build

In order:

1. `demo/scenarios.py` — define the 5 scenario templates
2. `demo/queue.py` — SQLite queue with `submissions` + `investigations` tables
3. `demo/injector.py` — FastAPI form server (port 8502)
4. `demo/agent_worker.py` — background worker loop
5. `ui/demo_dashboard.py` — Mission Control page (panels 1-3 + inbox)
6. QR code generation — print the local IP QR at startup
7. `make demo` target — starts all three processes (FastAPI + worker + Streamlit)

---

## Running the Demo

```bash
make demo
# starts: FastAPI on :8502, agent worker, Streamlit on :8501
# prints a QR code for the submission form
```

Open http://localhost:8501 on the projected screen (Mission Control).
Show the QR code on screen or print it — audience scans and submits.

---

## Error Handling

- If the agent takes too long (>60s), the submission row shows "investigating..." and does not block the feed
- If two submissions arrive at once, the queue processes them sequentially — only one active investigation at a time (simplifies the reasoning stream panel)
- If Claude CLI is not authenticated, the worker falls back to `--llm-backend mock` (recorded fixtures) automatically
- The graph panel shows the pre-built subgraph immediately on submission; node highlighting is additive and does not require the agent to finish

---

## Demo Script (3 min)

1. Show QR code on screen — "Scan this and send me a suspicious transaction"
2. First submission arrives — live feed lights up with the audience member's name
3. Agent begins investigating — reasoning stream fills in, graph nodes light up
4. Fraud detected — analyst inbox slides in with red alert
5. Click BLOCK CARD on screen — green confirmation
6. Take a second submission (legitimate one) — agent clears it, inbox stays quiet
7. "The graph remembers every case — the next investigation gets this one as precedent"
