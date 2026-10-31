"""Rule-based baseline mapper: generic banking vocabulary, no bank-specific rules, never sees the ground truth.

Output = the same JSON shape the Gemini mapper produces (see mapper_schema in gemini_mapper.py):
{"bank": ..., "mappings": [{"concept", "kind", "source_ids", "source", "confidence", "rationale"}]}
"""
from __future__ import annotations

import re

from onboarding.canonical import ATTRIBUTES, EDGES, VERTICES

ABBR = {"dbtr": "debtor payer", "cdtr": "creditor payee", "acct": "account", "pty": "party customer", "cshacct": "cash account",
        "txinf": "transaction", "trf": "transfer", "pmt": "payment", "inf": "information", "agt": "agent", "ctry": "country",
        "amt": "amount", "dt": "date", "dttm": "date time", "tm": "time", "sts": "status", "opng": "opening open", "opn": "open",
        "ownr": "owner", "svcr": "servicer", "bicfi": "bic", "ccy": "currency", "ref": "reference", "stmt": "statement ledger",
        "ft": "funds transfer", "tt": "teller", "ben": "beneficiary", "cust": "customer", "pan": "card number", "ip": "ip address",
        "kyc": "kyc", "aml": "aml", "sttlm": "settlement", "svclvl": "service level", "lclinstrm": "local instrument",
        "ctgy": "category", "rgltry": "regulatory", "rptg": "reporting", "orgnl": "original", "rtr": "return", "ustrd": "text"}
VCON = {  # concept -> {token: weight} for VERTEX names
    "Person": {"customer": 3, "person": 3, "party": 2, "client": 2, "individual": 2, "holder": 1},
    "Account": {"account": 3, "facility": 2},
    "Transaction": {"transaction": 3, "transfer": 2, "payment": 2, "execution": 2, "teller": 2, "funds": 1, "txn": 3},
    "Beneficiary": {"beneficiary": 3, "payee": 3, "counterparty": 2},
    "Device": {"device": 3, "terminal": 1, "fingerprint": 2},
    "IPAddress": {"ip": 3, "network": 2, "address": 1},
    "LoginEvent": {"login": 3, "authentication": 3, "signon": 3, "protocol": 2, "session": 2},
    "Card": {"card": 3, "issued": 2, "pan": 2},
    "Merchant": {"merchant": 3, "acquirer": 1},
    "InvestigationCase": {"case": 3, "investigation": 3, "dispute": 2},
}
VNEG = {"Transaction": {"order": 3, "request": 3, "statement": 3, "ledger": 3, "entry": 2, "return": 3, "header": 3, "regulatory": 3, "diagnosis": 3, "assessment": 2, "history": 3, "batch": 1},
        "Device": {"issued": 4, "allocation": 2}, "Person": {"plan": 2, "contact": 3}, "Account": {"company": 3},
        "InvestigationCase": {"diagnosis": 3, "assessment": 3}, "Card": {"transaction": 2}}
# attribute cues that add evidence for a vertex concept
VATTR = {"Merchant": ["merchant", "mcc", "category code"], "Card": ["pan", "expiry", "scheme", "card"], "IPAddress": ["ip", "anonymizer"],
         "Device": ["fingerprint", "operating system"], "InvestigationCase": ["case"], "LoginEvent": ["authentication", "sign"]}


def toks(name: str) -> list[str]:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    out = []
    for t in re.split(r"[^A-Za-z0-9]+", s):
        t = t.lower()
        if t:
            out += ABBR.get(t, t).split()
    return out


def _vscore(concept: str, vname: str, attrs: list[dict]) -> float:
    ts = toks(vname)
    sc = sum(w for t, w in VCON[concept].items() if t in ts)
    sc -= sum(w for t, w in VNEG.get(concept, {}).items() if t in ts)
    attr_text = " ".join(" ".join(toks(a["name"])) for a in attrs)
    sc += 0.5 * sum(1 for cue in VATTR.get(concept, []) if cue in attr_text)
    if concept == "Transaction":
        has_amt = any(a["type"] in ("DOUBLE", "FLOAT") and {"amount"} & set(toks(a["name"])) for a in attrs)
        has_time = any(a["type"] == "DATETIME" or {"date", "time"} & set(toks(a["name"])) for a in attrs)
        sc += 1.0 * has_amt + 0.5 * has_time
    return sc


def map_vertices(ddl: dict) -> dict[str, list[tuple[str, float]]]:
    out = {}
    for c in VERTICES:
        scored = sorted(((v, _vscore(c, v, a)) for v, a in ddl["vertices"].items()), key=lambda x: -x[1])
        best = scored[0][1] if scored else 0
        out[c] = [(v, s) for v, s in scored if s >= 2 and s >= 0.6 * best]
    return out


def _edge_options(ddl: dict, src_vs: set[str], dst_vs: set[str]) -> list[tuple[str, bool]]:
    """edge names (or their reverse names) that run src -> dst. bool = used the reverse edge."""
    res = []
    for name, e in ddl["edges"].items():
        for a, b in e["pairs"]:
            if a in src_vs and b in dst_vs:
                res.append((name, False))
            if e["reverse"] and b in src_vs and a in dst_vs:
                res.append((e["reverse"], True))
            if not e["directed"] and ((a in src_vs and b in dst_vs) or (b in src_vs and a in dst_vs)):
                res.append((name, False))
    return list(dict.fromkeys(res))


EDGE_CUES = {"INITIATED": ({"debit", "debtor", "payer", "debits", "initiated", "account"}, {"credit", "creditor", "ultimate", "ultmt", "agent"}),
             "PAYS_TO_ACCOUNT": ({"credit", "creditor", "credits"}, {"debit", "debtor", "ultimate", "ultmt", "agent", "counterparty"}),
             "OWNS": ({"owner", "ownr", "owns", "customer", "holder"}, {"joint"}),
             "PAYS": ({"beneficiary", "counterparty", "creditor", "payee"}, {"agent", "acct", "account", "ultimate", "ultmt"})}


def map_edges(ddl: dict, vmap: dict) -> list[dict]:
    res = []
    for en, (fc, tc, _meaning) in EDGES.items():
        src = {v for v, _ in vmap.get(fc, [])}
        dst = {v for v, _ in vmap.get(tc, [])}
        opts = _edge_options(ddl, src, dst) if src and dst else []
        if not opts:
            res.append({"concept": en, "kind": "unmapped", "source_ids": [], "source": "", "confidence": 0.6, "rationale": f"no edge between the vertices mapped to {fc} and {tc}"})
            continue
        pos, neg = EDGE_CUES.get(en, (set(), set()))
        scored = []
        for name, rev in opts:
            ts = set(toks(name))
            scored.append((name, len(ts & pos) - 2 * len(ts & neg), rev))
        best = max(s for _, s, _ in scored)
        keep = [n for n, s, _ in scored if s == best]
        res.append({"concept": en, "kind": "exact" if len(keep) <= 2 else "approximate", "source_ids": keep, "source": " ; ".join(keep),
                    "confidence": 0.6, "rationale": f"edge(s) between {fc} and {tc} vertices, best name cues"})
    return res


ACUES = {  # concept -> (name tokens wanted, types allowed or None, tokens to avoid)
    "Transaction.amount": ({"amount"}, ("DOUBLE", "FLOAT"), {"instructed", "retrd", "ctrl", "exchange", "sum", "balance", "limit"}),
    "Transaction.timestamp": ({"date", "time", "dt"}, None, {"value", "settlement", "reqd", "required", "execution"}),
    "Transaction.channel": ({"channel", "mechanism", "type", "service", "level"}, None, {"category", "purpose"}),
    "Account.open_date": ({"open", "opening", "start"}, None, set()),
    "Account.status": ({"status", "restrict", "restriction"}, None, {"record"}),
    "Account.kyc_score": ({"kyc", "score"}, ("DOUBLE", "FLOAT", "INT"), set()),
    "Person.anonymized_ssn_hash": ({"hash"}, None, {"name", "phone", "email", "contact"}),
    "Person.kyc_verified_at": ({"kyc", "verification", "verified", "review"}, None, set()),
    "Beneficiary.bank_identifier": ({"bic", "sort", "identifier", "bank"}, None, {"country", "name"}),
    "Beneficiary.name_hash": ({"name", "hash"}, None, set()),
    "InvestigationCase.status": ({"status"}, None, set()),
}
ATTR_VERTEX = {"Transaction": "Transaction", "Account": "Account", "Person": "Person", "Beneficiary": "Beneficiary", "InvestigationCase": "InvestigationCase"}


def map_attributes(ddl: dict, vmap: dict) -> list[dict]:
    res = []
    for ac, (want, types, avoid) in ACUES.items():
        concept = ac.split(".")[0]
        vs = [v for v, _ in vmap.get(ATTR_VERTEX[concept], [])]
        cands = []
        for v in vs:
            for a in ddl["vertices"][v]:
                if a["primary"] and "id" not in " ".join(toks(a["name"])):
                    pass
                ts = set(toks(a["name"]))
                if types and a["type"] not in types:
                    continue
                s = len(ts & want) - 2 * len(ts & avoid)
                if ac == "Transaction.timestamp" and a["type"] == "DATETIME":
                    s += 1
                if ac.endswith("kyc_verified_at") and not ({"date", "dt"} & ts or a["type"] == "DATETIME"):
                    s -= 2
                if ac == "Account.open_date" and not ({"date", "dt"} & ts or a["type"] == "DATETIME"):
                    s -= 2
                if s > 0:
                    cands.append((f"{v}.{a['name']}", s))
        if not cands:
            res.append({"concept": ac, "kind": "unmapped", "source_ids": [], "source": "", "confidence": 0.5, "rationale": "no attribute with matching name/type on the mapped vertices"})
            continue
        best = max(s for _, s in cands)
        keep = [n for n, s in cands if s == best][:3]
        res.append({"concept": ac, "kind": "exact" if best >= 2 else "approximate", "source_ids": keep, "source": " ; ".join(keep), "confidence": 0.5, "rationale": "attribute name/type cues"})
    return res


def map_bank(ddl: dict) -> dict:
    vmap = map_vertices(ddl)
    maps = []
    for c in VERTICES:
        ids = [v for v, _ in vmap[c]]
        best = vmap[c][0][1] if vmap[c] else 0
        maps.append({"concept": c, "kind": "unmapped" if not ids else "exact" if best >= 3 else "approximate", "source_ids": ids, "source": " ; ".join(ids),
                     "confidence": 0.6, "rationale": "vertex name/attribute vocabulary"})
    maps += map_edges(ddl, vmap)
    maps += map_attributes(ddl, vmap)
    maps.append({"concept": "account_under_investigation", "kind": "unmapped", "source_ids": [], "source": "", "confidence": 0.3, "rationale": "baseline does not infer flags"})
    return {"bank": ddl["graph"], "mapper": "heuristic", "mappings": maps}
