"""onboarding/: DDL parser, ground-truth reader (scoring only), baseline mapper, scorer, Gemini mapper guards. Stdlib only."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from onboarding import gemini_mapper as gm  # noqa: E402
from onboarding.canonical import ATTRIBUTES, EDGES, VERTICES  # noqa: E402
from onboarding.ddl import parse_ddl, strip_comments  # noqa: E402
from onboarding.ground_truth import parse_ground_truth  # noqa: E402
from onboarding.heuristic import map_bank as heuristic_map  # noqa: E402
from onboarding.score import score  # noqa: E402

DS = ROOT / "dataset"
BANKS = {"bank1_iso20022_payments.gsql": (10, 19), "bank2_bian_service_domains.gsql": (16, 21), "bank3_core_banking_t24.gsql": (11, 18)}


def test_parser_counts():
    for f, (nv, ne) in BANKS.items():
        d = parse_ddl(DS / f)
        assert (len(d["vertices"]), len(d["edges"])) == (nv, ne), f


def test_comments_never_reach_the_mapper():
    text = strip_comments((DS / "bank1_iso20022_payments.gsql").read_text())
    assert "Expected mapping" not in text and "ground truth" not in text.lower()
    assert "Expected mapping" not in gm.build_prompt(parse_ddl(DS / "bank1_iso20022_payments.gsql"))


def test_ground_truth_blocks_parse():
    gt = parse_ground_truth(DS / "bank3_core_banking_t24.gsql")
    assert gt["Transaction"]["kind"] == "exact" and gt["Merchant"]["kind"] == "unmapped" and gt["InvestigationCase"]["kind"] == "unmapped"
    assert "STMT_ENTRY" in gt["Transaction"]["source"]


def test_baseline_beats_chance_and_scorer_is_consistent():
    tot = ok = 0
    for f in BANKS:
        d = parse_ddl(DS / f)
        r = score(heuristic_map(d), parse_ground_truth(DS / f), d)
        tot += r["n"]
        ok += r["correct"]
        assert 0 <= r["kind_accuracy"] <= 1
    assert ok / tot > 0.45, (ok, tot)


def test_a_perfect_mapping_scores_perfectly():
    f = "bank3_core_banking_t24.gsql"
    d, gt = parse_ddl(DS / f), parse_ground_truth(DS / f)
    from onboarding.score import _gt_ids

    perfect = {"mappings": [{"concept": c, "kind": g["kind"], "source_ids": sorted(_gt_ids(g["source"], d))} for c, g in gt.items()]}
    assert score(perfect, gt, d)["correct_rate"] == 1.0


def test_gemini_mapper_rejects_invented_ids_and_downgrades():
    d = parse_ddl(DS / "bank1_iso20022_payments.gsql")
    reply = {"mappings": [
        {"concept": "Person", "kind": "exact", "source_ids": ["Pty"], "confidence": 0.9, "rationale": "r"},
        {"concept": "Merchant", "kind": "exact", "source_ids": ["MerchantMaster"], "confidence": 0.9, "rationale": "invented"},
        {"concept": "Transaction.amount", "kind": "exact", "source_ids": ["CdtTrfTxInf.IntrBkSttlmAmt", "CdtTrfTxInf.Bogus"], "confidence": 0.5, "rationale": "r"},
        {"concept": "NotAConcept", "kind": "exact", "source_ids": ["Pty"]},
    ]}
    out = gm.map_bank(d, post=lambda model, prompt: json.dumps(reply), model="m")
    by = {m["concept"]: m for m in out["mappings"]}
    assert by["Merchant"]["kind"] == "unmapped" and by["Merchant"]["source_ids"] == []
    assert {"concept": "Merchant", "id": "MerchantMaster"} in out["rejected_ids"]
    assert by["Transaction.amount"]["source_ids"] == ["CdtTrfTxInf.IntrBkSttlmAmt"]
    assert "NotAConcept" not in by and len(out["mappings"]) == len(VERTICES) + len(EDGES) + len(ATTRIBUTES)
    assert "Transaction.amount" in out["needs_human_review"] and "Person" not in out["needs_human_review"]


def test_gemini_mapper_retries_bad_json_then_fails_closed():
    d = parse_ddl(DS / "bank2_bian_service_domains.gsql")
    calls = []

    def bad(model, prompt):
        calls.append(1)
        return "not json at all"

    try:
        gm.map_bank(d, post=bad, model="m")
        raise AssertionError("should have raised")
    except RuntimeError as e:
        assert "failed after 3 attempts" in str(e) and len(calls) == 3
