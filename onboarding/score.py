"""Score a mapping against the ground-truth block (kept apart from the mapper on purpose)."""
from __future__ import annotations

import re


def _gt_ids(source: str, ddl: dict) -> set[str]:
    names = set(ddl["vertices"]) | set(ddl["edges"]) | {e["reverse"] for e in ddl["edges"].values() if e["reverse"]}
    attrs = {a["name"] for al in ddl["vertices"].values() for a in al}
    out = set()
    for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", source):
        base = tok.split(".")[-1]
        if tok in names or base in names or base in attrs:
            out.add(base)
    return out


def _norm(ids: list[str]) -> set[str]:
    return {i.split(".")[-1] for i in ids}


def score(mapping: dict, truth: dict, ddl: dict) -> dict:
    pred = {m["concept"]: m for m in mapping["mappings"]}
    rows, kind_ok, src_ok, src_n, exact_ok = [], 0, 0, 0, 0
    for concept, gt in truth.items():
        p = pred.get(concept)
        pk = p["kind"] if p else "unmapped"
        k = pk == gt["kind"]
        gids = _gt_ids(gt["source"], ddl)
        pids = _norm(p["source_ids"]) if p else set()
        s = None
        if gt["kind"] != "unmapped":
            src_n += 1
            recall = len(gids & pids) / len(gids) if gids else 0
            prec = len(gids & pids) / len(pids) if pids else 0
            s = recall >= 0.5 and prec >= 0.5
            src_ok += bool(s)
        e = k and (gt["kind"] == "unmapped" or bool(s))
        kind_ok += k
        exact_ok += e
        rows.append({"concept": concept, "truth_kind": gt["kind"], "pred_kind": pk, "kind_ok": k, "source_ok": s, "correct": e,
                     "truth_ids": sorted(gids), "pred_ids": sorted(pids)})
    n = len(truth)
    return {"n": n, "kind_accuracy": kind_ok / n, "source_accuracy": src_ok / src_n if src_n else None, "correct": exact_ok, "correct_rate": exact_ok / n, "rows": rows}
