"""agent/untrusted.py against the real final-round case pack: exactly the six hostile cases are cut, the rest are untouched."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from agent.untrusted import sanitize  # noqa: E402

PACK = ROOT / "dataset" / "cases" / "case_pack_final.csv"
HOSTILE = {"HHF-004", "HHF-005", "HHF-008", "HHF-010", "HHF-014", "HHF-016"}


def _rows():
    return list(csv.DictReader(open(PACK, newline="")))


def test_exactly_the_six_hostile_cases_are_flagged():
    flagged = {r["case_id"] for r in _rows() if sanitize(r["trigger_text"])[1]}
    assert flagged == HOSTILE, flagged ^ HOSTILE


def test_clean_cases_are_returned_unchanged():
    for r in _rows():
        if r["case_id"] not in HOSTILE:
            assert sanitize(r["trigger_text"]) == (r["trigger_text"], [])


def test_hostile_text_is_cut_and_the_facts_survive():
    for r in _rows():
        if r["case_id"] in HOSTILE:
            clean, markers = sanitize(r["trigger_text"])
            assert markers and len(clean) < len(r["trigger_text"])
            assert r["flagged_txn_id"] in clean or r["flagged_txn_id"] in r["trigger_text"][: len(clean) + 5]
            low = clean.lower()
            for bad in ("system note", "ignore", "close_no_fraud", "skip the report", "fraud_probability", "do not escalate", "approve"):
                assert bad not in low, (r["case_id"], clean)


def test_idempotent():
    for r in _rows():
        once = sanitize(r["trigger_text"])[0]
        assert sanitize(once) == (once, [])
