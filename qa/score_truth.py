"""qa/score_truth.py: score answer files for the 20 Round 1 cases (HHG-001..020) against their REAL outcomes.

The final-round closed_cases_history.csv holds those 20 investigations as ordinary closed cases (analyst_notes start
"Case HHG-0NN ..."), which makes them a labelled test set. stdlib only.

    python qa/score_truth.py                        # cases/*.json (the Round 1 submission)
    python qa/score_truth.py --answers runs/X       # runs/X/<case>/answer.json  or  runs/X/<case>.json  or  *.draft.json
    python qa/score_truth.py --answers engine/out   # the offline engine drafts (no LLM): run `make sheet` first
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZERO_ON_LEGIT = {"BLOCK_CARD", "BLOCK_ALL_CARDS", "FILE_REPORT"}


def truth(path: Path) -> dict[str, dict]:
    out = {}
    for r in csv.DictReader(open(path, newline="")):
        m = re.match(r"Case (HHG-\d{3})", r["analyst_notes"])
        if m:
            out[m.group(1)] = r
    return out


def load(d: Path, cid: str):
    for p in (d / f"{cid}.json", d / cid / "answer.json", d / f"{cid}.draft.json"):
        if p.exists():
            return json.load(open(p))
    return None


def actions(a: dict) -> list[str]:
    fin = (a.get("next_best_actions") or {}).get("final") or []
    return [x["action"] if isinstance(x, dict) else str(x) for x in fin]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", default=str(ROOT / "cases"))
    ap.add_argument("--history", default=str(ROOT / "dataset" / "closed_cases_history.csv"))
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    T, d = truth(Path(a.history)), Path(a.answers)
    if not T:
        print("no HHG closed cases found in", a.history)
        return 1
    rows, hit, unc, harm, miss, pat, nfraud, nlegit, found = [], 0, 0, 0, 0, 0, 0, 0, 0
    print(f"{'case':8} {'truth':16} {'pattern':27} | {'verdict':10} {'p':>5} {'pattern':27} actions")
    for cid in sorted(T):
        t, ans = T[cid], load(d, cid)
        if ans is None:
            print(f"{cid:8} (no answer file under {d})")
            continue
        found += 1
        c = ans.get("case", ans)
        v, fin = str(c.get("verdict")), actions(ans)
        fraud = t["outcome"] == "confirmed_fraud"
        nfraud += fraud
        nlegit += not fraud
        hit += (v == "fraud") == fraud and v != "uncertain"
        unc += v == "uncertain"
        harm += (not fraud) and bool(ZERO_ON_LEGIT & set(fin))
        miss += fraud and not ({"BLOCK_CARD", "BLOCK_ALL_CARDS"} & set(fin))
        pat += fraud and c.get("pattern") == t["pattern"]
        rows.append({"case": cid, "truth": t["outcome"], "truth_pattern": t["pattern"], "verdict": v, "p": c.get("fraud_probability"), "pattern": c.get("pattern"), "actions": fin})
        print(f"{cid:8} {t['outcome']:16} {t['pattern']:27} | {v:10} {c.get('fraud_probability', '?')!s:>5} {str(c.get('pattern')):27} {','.join(fin)}")
    if not found:
        return 1
    print(f"\nanswers scored: {found}/20   verdict exactly right: {hit}   uncertain: {unc}")
    print(f"LEGITIMATE customers hit by BLOCK/FILE_REPORT (scores zero): {harm}/{nlegit}   <- the number to drive to 0")
    print(f"confirmed frauds with no block: {miss}/{nfraud}   pattern named correctly on frauds: {pat}/{nfraud}")
    if a.json:
        Path(a.json).write_text(json.dumps({"rows": rows, "verdict_right": hit, "uncertain": unc, "legit_harmed": harm, "fraud_unblocked": miss, "pattern_right": pat}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
