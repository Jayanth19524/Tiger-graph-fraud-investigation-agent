"""Extract the 'Expected mapping (ground truth)' block from a schema file's header comments.

Used ONLY to score a mapper's output. Never feed this to the mapper itself.
Returns {concept: {"kind": exact|approximate|unmapped, "source": str}} where concept is a vertex
(Person), an edge (OWNS), an attribute (Transaction.amount) or a flag (account_under_investigation).
A line may list several concepts that share one verdict, e.g. "Device, IPAddress, Card   unmapped".
"""
from __future__ import annotations

import re
from pathlib import Path

_LINE = re.compile(r"^#\s{3}(\S.*?)\s{2,}(exact|approximate|unmapped)\b\s*(.*)$")


def parse_ground_truth(path: str | Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    on = False
    last: list[str] = []
    for raw in Path(path).read_text().splitlines():
        if "Expected mapping" in raw:
            on = True
            continue
        if not on:
            continue
        if not raw.startswith("#"):
            break
        m = _LINE.match(raw)
        if m:
            names = [n.strip() for n in m.group(1).split(",") if n.strip()]
            for n in names:
                out[n] = {"kind": m.group(2), "source": m.group(3).strip()}
            last = names
        elif last and raw.startswith("#" + " " * 20):  # continuation of the previous source text
            for n in last:
                out[n]["source"] += " " + raw.lstrip("# ").strip()
    return out
