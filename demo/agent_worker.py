"""demo/agent_worker.py — background worker: polls the queue, queries DuckDB, calls Gemini.

Run: uv run python -m demo.agent_worker
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

import duckdb
from google import genai

from demo import queue as q

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s")

POLL_INTERVAL_S = 1.0
REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = REPO_ROOT / "data" / "hhgoa_engine.duckdb"

_client: genai.Client | None = None


def _gemini() -> genai.Client:
    global _client
    if _client is None:
        api_key = os.environ.get("GEMINI_API_KEY", "")
        if not api_key:
            env_file = REPO_ROOT / ".env"
            if env_file.exists():
                for line in env_file.read_text().splitlines():
                    if line.startswith("GEMINI_API_KEY="):
                        api_key = line.split("=", 1)[1].strip()
                        break
        _client = genai.Client(api_key=api_key)
    return _client


def _db_context(amount: float, merchant: str) -> str:
    """Pull real transaction stats from DuckDB to ground the Gemini prompt."""
    try:
        db = duckdb.connect(str(DB_PATH), read_only=True)

        similar = db.execute("""
            SELECT COUNT(*) as n, ROUND(AVG(risk_score),3) as avg_risk,
                   ROUND(MAX(risk_score),3) as max_risk,
                   SUM(CASE WHEN risk_score > 0.7 THEN 1 ELSE 0 END) as high_risk_count
            FROM txc WHERE amt BETWEEN ? AND ?
        """, [amount * 0.5, amount * 2.0]).fetchone()

        fraud_cards = db.execute("""
            SELECT COUNT(*) as cards_with_fraud,
                   ROUND(AVG(n_prior_fraud_cases),2) as avg_fraud_cases
            FROM card_feat WHERE n_prior_fraud_cases > 0
        """).fetchone()

        risky_devs = db.execute("""
            SELECT COUNT(*) as risky_devices
            FROM device_profile WHERE n_fraud_cases > 0
        """).fetchone()

        burst_stat = ""
        if "crypto" in merchant.lower() or "wire" in merchant.lower():
            burst = db.execute("""
                SELECT COUNT(*) as burst_candidates
                FROM card_feat WHERE burst_lookalike_ids != '[]'
            """).fetchone()
            burst_stat = f"\n- Cards with burst patterns in DB: {burst[0]}"

        db.close()

        return (
            f"Real database context:\n"
            f"- Transactions in ₹{amount*0.5:.0f}–₹{amount*2:.0f} range: {similar[0]} found, "
            f"avg risk={similar[1]}, max risk={similar[2]}, high-risk count={similar[3]}\n"
            f"- Cards with prior fraud cases in system: {fraud_cards[0]} "
            f"(avg {fraud_cards[1]} cases each)\n"
            f"- Devices linked to past fraud: {risky_devs[0]}{burst_stat}"
        )
    except Exception as e:
        log.warning("DuckDB context failed: %s", e)
        return "Database context unavailable."


def _build_prompt(submission: dict, db_context: str) -> str:
    name = submission["name"]
    amount = submission["amount_usd"]
    merchant = submission["merchant"]
    card = submission["card_last4"]
    return f"""You are an AI fraud analyst at a bank. Analyze this transaction and give a verdict.

Transaction:
- Customer: {name}
- Amount: ₹{amount:,.0f}
- Merchant: {merchant}
- Card (last 4): ****{card}

{db_context}

Rules:
- High amount + Crypto Exchange or Wire Transfer = fraud signal
- ATM Withdrawal with low amount = possible money mule
- Amazon or Gas Station with normal amount = likely legitimate

Respond ONLY with valid JSON, no markdown fences:
{{
  "verdict": "fraud or legitimate",
  "pattern": "one of: burst_fraud, device_ring, identity_theft, money_mule, none",
  "description": "2-3 sentences explaining reasoning using the data",
  "exposure_usd": estimated rupee exposure as integer,
  "recommended_action": "BLOCK_CARD if fraud else CLOSE_NO_FRAUD",
  "graph_nodes": ["C-{name[:4].upper()}", "TX-{int(amount)}", "DEV-{card}"]
}}"""


def _parse_response(text: str) -> dict:
    text = re.sub(r"^```[a-z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text)
    return json.loads(text.strip())


def _heuristic(submission: dict) -> dict:
    m = submission["merchant"].lower()
    amount = submission["amount_usd"]
    name = submission["name"]
    card = submission["card_last4"]
    is_fraud = "crypto" in m or "wire" in m or amount > 5000
    return {
        "verdict": "fraud" if is_fraud else "legitimate",
        "pattern": "burst_fraud" if is_fraud else "none",
        "description": (
            "High-risk merchant or large amount — matches known fraud patterns."
            if is_fraud else
            "Transaction appears normal based on merchant and amount."
        ),
        "exposure_usd": int(amount * 3) if is_fraud else 0,
        "recommended_action": "BLOCK_CARD" if is_fraud else "CLOSE_NO_FRAUD",
        "graph_nodes": [f"C-{name[:4].upper()}", f"TX-{int(amount)}", f"DEV-{card}"],
    }


def process(submission: dict) -> None:
    log.info("investigating %s — ₹%.0f at %s",
             submission["name"], submission["amount_usd"], submission["merchant"])

    db_context = _db_context(submission["amount_usd"], submission["merchant"])
    prompt = _build_prompt(submission, db_context)

    try:
        response = _gemini().models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        result = _parse_response(response.text)
        log.info("Gemini verdict: %s / %s", result.get("verdict"), result.get("pattern"))
    except Exception as e:
        log.error("Gemini failed: %s — using heuristic fallback", e)
        result = _heuristic(submission)

    data = {
        "verdict": result.get("verdict", "legitimate"),
        "pattern": result.get("pattern", "none"),
        "exposure_usd": int(result.get("exposure_usd", 0)),
        "description": result.get("description", ""),
        "graph_nodes": result.get("graph_nodes", []),
        "recommended_action": result.get("recommended_action", "CLOSE_NO_FRAUD"),
        "headline": (
            f"{submission['name']}'s transaction on card ****{submission['card_last4']} — "
            f"₹{submission['amount_usd']:,.0f} at {submission['merchant']}"
        ),
    }
    q.complete(submission["id"], data)
    log.info("completed: %s / %s", data["verdict"], data["pattern"])


def run() -> None:
    log.info("agent worker started (Gemini + DuckDB) — polling every %.1fs", POLL_INTERVAL_S)
    q.init_db()
    while True:
        submission = q.next_queued()
        if submission:
            process(submission)
        else:
            time.sleep(POLL_INTERVAL_S)


if __name__ == "__main__":
    run()
