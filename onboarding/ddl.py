"""Parse a bank's GSQL DDL into a plain structure the mapper can reason about.

Comment lines (#, //) are dropped on purpose: the schema files carry an
"Expected mapping (ground truth)" block in their header comments. That block is
for SCORING only (see ground_truth.py). The mapper must never read it.
"""
from __future__ import annotations

import re
from pathlib import Path

_VERTEX = re.compile(r"ADD\s+VERTEX\s+(\w+)\s*\((.*?)\)\s*(?:WITH|;)", re.S)
_EDGE = re.compile(r"ADD\s+(DIRECTED|UNDIRECTED)\s+EDGE\s+(\w+)\s*\((.*?)\)\s*(?:WITH\s+REVERSE_EDGE\s*=\s*\"(\w+)\")?\s*;", re.S)


def strip_comments(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(("#", "//")))


def _attrs(body: str) -> list[dict]:
    out = []
    for part in body.split(","):
        toks = part.split()
        if not toks:
            continue
        if toks[0] == "PRIMARY_ID":
            out.append({"name": toks[1], "type": toks[2], "primary": True})
        elif len(toks) >= 2:
            out.append({"name": toks[0], "type": toks[1], "primary": False})
    return out


def _edge_pairs(body: str) -> tuple[list[tuple[str, str]], list[dict]]:
    pairs, attrs = [], []
    for seg in body.split("|"):
        m = re.match(r"\s*FROM\s+(\w+)\s*,\s*TO\s+(\w+)\s*(?:,(.*))?$", seg.strip(), re.S)
        if not m:
            continue
        pairs.append((m.group(1), m.group(2)))
        if m.group(3):
            attrs = _attrs(m.group(3))
    return pairs, attrs


def parse_ddl(path: str | Path) -> dict:
    text = strip_comments(Path(path).read_text())
    vertices = {m.group(1): _attrs(m.group(2)) for m in _VERTEX.finditer(text)}
    edges = {}
    for m in _EDGE.finditer(text):
        pairs, attrs = _edge_pairs(m.group(3))
        edges[m.group(2)] = {"directed": m.group(1) == "DIRECTED", "pairs": pairs, "attrs": attrs, "reverse": m.group(4)}
    graph = re.search(r"CREATE\s+GRAPH\s+(\w+)", text)
    return {"graph": graph.group(1) if graph else Path(path).stem, "vertices": vertices, "edges": edges}
