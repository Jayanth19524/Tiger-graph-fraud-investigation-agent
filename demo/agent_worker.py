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
