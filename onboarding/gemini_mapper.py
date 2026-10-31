"""Gemini schema mapper: reads one bank's parsed DDL, proposes a mapping onto the canonical model.

stdlib only (plain HTTPS call, key in a header, never printed). Safeguards:
  * the model sees the parsed DDL only (comments, incl. any ground-truth block, were stripped by ddl.py)
  * every source id it returns must exist in the bank's schema; unknown ids are rejected and reported,
    and a mapping left with no valid id is downgraded to "unmapped"
  * low confidence or "approximate" mappings go to the human-review list (nothing is applied without approval)
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from onboarding.canonical import ATTRIBUTES, EDGES, KINDS, VERTICES

BASE = "https://generativelanguage.googleapis.com/v1beta"
ATTEMPTS = 3


def _key() -> str:
    for n in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if os.environ.get(n):
            return os.environ[n].strip()
    env = Path(__file__).resolve().parents[1] / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith(("GEMINI_API_KEY=", "GOOGLE_API_KEY=")):
                v = line.split("=", 1)[1].split(" #")[0].strip().strip("\"'")
                if v:
                    return v
    return ""


def _post(model: str, prompt: str) -> str:
    key = _key()
    if not key:
        raise RuntimeError("no GEMINI_API_KEY in the environment or .env")
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 16000}}
    req = urllib.request.Request(f"{BASE}/models/{model}:generateContent", data=json.dumps(body).encode(),
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Gemini HTTP {e.code}: {e.read().decode()[:300]}") from None
    cands = out.get("candidates") or []
    if not cands:
        raise RuntimeError(f"Gemini returned no candidates: {str(out)[:300]}")
    return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []) if not p.get("thought"))


def schema_text(ddl: dict) -> str:
    lines = [f"GRAPH {ddl['graph']}", "VERTICES:"]
    for v, attrs in ddl["vertices"].items():
        lines.append(f"  {v}(" + ", ".join(f"{a['name']}:{a['type']}{'*' if a['primary'] else ''}" for a in attrs) + ")")
    lines.append("EDGES (reverse edge name in brackets; a reverse edge runs the other way):")
    for n, e in ddl["edges"].items():
        pairs = " | ".join(f"{a}->{b}" for a, b in e["pairs"])
        extra = ("; attrs " + ",".join(a["name"] for a in e["attrs"])) if e["attrs"] else ""
        lines.append(f"  {n} [{e['reverse'] or 'undirected' if not e['directed'] else e['reverse'] or 'none'}]: {pairs}{extra}")
    return "\n".join(lines)


def build_prompt(ddl: dict) -> str:
    canon = {"vertices": VERTICES, "edges": {k: {"from": v[0], "to": v[1], "meaning": v[2]} for k, v in EDGES.items()},
             "attributes": ATTRIBUTES}
    concepts = list(VERTICES) + list(EDGES) + list(ATTRIBUTES)
    return f"""You map a bank's graph schema onto a canonical fraud-investigation model.

CANONICAL MODEL (JSON):
{json.dumps(canon, indent=1)}

BANK SCHEMA ({ddl['graph']}). Names are exactly as in the bank's DDL; '*' marks the primary id:
{schema_text(ddl)}

For EVERY one of these {len(concepts)} concepts, in this order, give one mapping:
{json.dumps(concepts)}

Rules:
- kind "exact": a direct equivalent exists. kind "approximate": usable, but only with a filter/condition (for example a role flag), a derived value, a coded or string-typed value, an attribute standing in for a vertex, or a flag standing in for a relationship. kind "unmapped": this bank holds no such data.
- "source_ids" lists ONLY names that exist in the schema above: vertex names, edge names, reverse-edge names, or attribute names (write attributes as Vertex.attribute). For an edge concept that runs against the bank's edge direction, give the REVERSE edge name. Several ids are allowed when the concept spans several types.
- Transaction = the money movement that was actually executed or posted. Do NOT pick payment orders or requests, ledger or statement lines, returns, headers or regulatory records, unless nothing else exists.
- Device = a customer's access device (phone, browser, terminal). A bank-issued payment card is a Card, never a Device.
- Prefer the debtor / payer side for INITIATED and the creditor side for PAYS_TO_ACCOUNT. Do not use "ultimate" parties.
- An internal case is a case/investigation record. A model score, an alert flag or a block code is not a case.
- Do not invent names. If unsure, choose "approximate" with low confidence, or "unmapped".

Reply with ONLY this JSON: {{"mappings":[{{"concept":"...","kind":"exact|approximate|unmapped","source_ids":["..."],"source":"short human description incl. any filter","confidence":0.0,"rationale":"one sentence"}}]}}"""


def valid_names(ddl: dict) -> set[str]:
    names = set(ddl["vertices"]) | set(ddl["edges"]) | {e["reverse"] for e in ddl["edges"].values() if e["reverse"]}
    attrs = {a["name"] for al in ddl["vertices"].values() for a in al}
    attrs |= {a["name"] for e in ddl["edges"].values() for a in e["attrs"]}
    return names | attrs | {f"{v}.{a['name']}" for v, al in ddl["vertices"].items() for a in al}


def validate(raw_mappings: list[dict], ddl: dict) -> tuple[list[dict], list[dict]]:
    """-> (clean mappings, rejected ids). Unknown ids are dropped; a mapping with none left becomes unmapped."""
    ok_names, rejected, clean, seen = valid_names(ddl), [], [], set()
    for m in raw_mappings:
        c = str(m.get("concept", ""))
        if c in seen or c not in {*VERTICES, *EDGES, *ATTRIBUTES, "account_under_investigation"}:
            continue
        seen.add(c)
        ids = [str(i) for i in (m.get("source_ids") or [])]
        good = [i for i in ids if i in ok_names]
        rejected += [{"concept": c, "id": i} for i in ids if i not in ok_names]
        kind = m.get("kind") if m.get("kind") in KINDS else "unmapped"
        if kind != "unmapped" and not good:
            kind = "unmapped"
        try:
            conf = max(0.0, min(1.0, float(m.get("confidence", 0.5))))
        except (TypeError, ValueError):
            conf = 0.5
        clean.append({"concept": c, "kind": kind, "source_ids": good, "source": str(m.get("source", "")), "confidence": conf,
                      "rationale": str(m.get("rationale", ""))[:300]})
    for c in [*VERTICES, *EDGES, *ATTRIBUTES]:
        if c not in seen:
            clean.append({"concept": c, "kind": "unmapped", "source_ids": [], "source": "", "confidence": 0.0, "rationale": "the model returned no mapping for this concept"})
    return clean, rejected


def map_bank(ddl: dict, post: Callable[[str, str], str] | None = None, model: str = "") -> dict:
    post = post or _post
    model = model or os.getenv("GEMINI_MODEL") or "gemini-2.5-pro"
    prompt, last = build_prompt(ddl), ""
    for _ in range(ATTEMPTS):
        try:
            raw = post(model, prompt)
            data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
            clean, rejected = validate(data["mappings"], ddl)
            review = [m["concept"] for m in clean if m["kind"] == "approximate" or (m["kind"] != "unmapped" and m["confidence"] < 0.7)]
            return {"bank": ddl["graph"], "mapper": f"gemini:{model}", "mappings": clean, "rejected_ids": rejected, "needs_human_review": review}
        except (ValueError, KeyError, TypeError) as e:
            last = f"{type(e).__name__}: {str(e)[:200]}"
    raise RuntimeError(f"Gemini mapper failed after {ATTEMPTS} attempts: {last}")
