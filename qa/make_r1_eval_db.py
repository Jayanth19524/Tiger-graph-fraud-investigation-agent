"""qa/make_r1_eval_db.py: a leak-free facts DB for backtesting on the 20 Round 1 cases (HHG-001..020).

The final-round closed-case history contains those 20 cases as closed cases (CC-5566..CC-5585) with the same opened_at,
and the engine's precedent lookups use `opened_at <= as_of`, so each HHG case would find its own answer. This copies the
engine facts DB, removes those 20 closed cases (and their transactions), and swaps the case pack for the Round 1 one.

    uv run python qa/make_r1_eval_db.py
    ENGINE_FACTS_DB=data/r1eval.duckdb uv run python -m engine.run_cases --out runs/r1-eval --sheet runs/r1-eval/sheet.md
    python qa/score_truth.py --answers runs/r1-eval
"""
from __future__ import annotations

import argparse
import shutil
import sys

import duckdb


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="data/hhgoa_engine.duckdb")
    ap.add_argument("--out", default="data/r1eval.duckdb")
    ap.add_argument("--pack", default="data/raw_r1/case_pack_round1.csv")
    a = ap.parse_args()
    shutil.copyfile(a.src, a.out)
    con = duckdb.connect(a.out)
    ids = [r[0] for r in con.execute("SELECT case_id FROM cc WHERE analyst_notes LIKE 'Case HHG-%'").fetchall()]
    if len(ids) != 20:
        print(f"FAIL: expected 20 HHG closed cases in {a.src}, found {len(ids)}. Rebuild the facts DB from the combined data first.")
        return 1
    con.execute("DELETE FROM cc_txn WHERE case_id IN (SELECT case_id FROM cc WHERE analyst_notes LIKE 'Case HHG-%')")
    con.execute("DELETE FROM cc WHERE analyst_notes LIKE 'Case HHG-%'")
    con.execute(f"""CREATE OR REPLACE TABLE cp AS
        SELECT case_id, opened_at::TIMESTAMP AS opened_at, trigger_type, trigger_text, flagged_txn_id, card_id, customer_id,
               TRY_CAST(risk_score AS DOUBLE) AS risk_score
        FROM read_csv('{a.pack}', header=true, all_varchar=true)""")
    n_cc, n_cp = con.execute("SELECT (SELECT count(*) FROM cc), (SELECT count(*) FROM cp)").fetchone()
    con.close()
    print(f"ok: {a.out}  closed cases {n_cc:,} (the 20 HHG records removed), case pack {n_cp} Round 1 cases")
    return 0 if (n_cc == 5_565 and n_cp == 20) else 1


if __name__ == "__main__":
    sys.exit(main())
