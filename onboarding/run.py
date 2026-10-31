"""python -m onboarding.run [--mapper heuristic|gemini] [--bank bank1_iso20022_payments.gsql] [--verbose]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from onboarding.ddl import parse_ddl
from onboarding.ground_truth import parse_ground_truth
from onboarding.score import score

DATASET = Path(__file__).resolve().parents[1] / "dataset"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mapper", default="heuristic", choices=["heuristic", "gemini"])
    ap.add_argument("--bank", default="")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    files = [DATASET / a.bank] if a.bank else sorted(DATASET.glob("bank*.gsql"))
    tot_n = tot_ok = 0
    results = {}
    for f in files:
        ddl = parse_ddl(f)
        if a.mapper == "gemini":
            from onboarding.gemini_mapper import map_bank
        else:
            from onboarding.heuristic import map_bank
        mapping = map_bank(ddl)
        res = score(mapping, parse_ground_truth(f), ddl)
        results[f.name] = {"mapping": mapping, "score": res}
        tot_n += res["n"]
        tot_ok += res["correct"]
        sa = res["source_accuracy"]
        print(f"{f.name:34s} correct {res['correct']:>2}/{res['n']:<2} ({res['correct_rate']:.0%})  kind {res['kind_accuracy']:.0%}  source {'n/a' if sa is None else f'{sa:.0%}'}")
        if a.verbose:
            for r in res["rows"]:
                flag = "ok " if r["correct"] else "BAD"
                print(f"   {flag} {r['concept']:30s} truth {r['truth_kind']:11s} {','.join(r['truth_ids'])[:44]:44s} | pred {r['pred_kind']:11s} {','.join(r['pred_ids'])[:50]}")
    print(f"{'TOTAL':34s} correct {tot_ok}/{tot_n} ({tot_ok / tot_n:.0%})  mapper={a.mapper}")
    if a.out:
        Path(a.out).write_text(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
