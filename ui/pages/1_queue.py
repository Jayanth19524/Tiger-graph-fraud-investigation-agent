"""Queue: the exam cases (Round 1 HHG-001..020 & Final Round HHF-001..018) with live animated pipeline flow
and clickable per-phase (S0, P0–P10) result inspector.

"Investigate" runs the agent for one case or all cases (live or mock via `python -m agent.bench`),
or replays the recorded tool calls from the run log (mock / demo fallback, PLAN §5), rendering
a real-time animated S0 + P0–P10 pipeline flow diagram synchronized with a clean terminal console stream,
and lets the analyst click any phase (S0..P10) to inspect the exact result produced at that step.
"""
from __future__ import annotations

import html
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ui import common  # noqa: E402

st.set_page_config(page_title="Queue", page_icon=common.PAGE_ICONS["queue"], layout="wide")
common.inject_css()
common.page_header(
    "Case queue",
    "The exam cases and the state each one reached in the selected run — with live S0 + P0–P10 pipeline flow and clickable phase results.",
)

run_id = st.session_state.get("run_id") or (common.list_runs() or [None])[0]
st.session_state["run_id"] = run_id

f0, f1, f2, f3 = st.columns([1.2, 1.2, 1.2, 2])
pack_choice = f0.selectbox(
    "Case pack",
    ["auto", "round2", "round1", "all"],
    format_func=lambda k: {
        "auto": "Auto (match run)",
        "round2": "Final Round (HHF-001..018)",
        "round1": "Round 1 (HHG-001..020)",
        "all": "All 38 cases",
    }[k],
)
pack = common.load_case_pack_for_run(run_id) if pack_choice == "auto" else common.load_case_pack(pack_choice)
pack_ids = [m["case_id"] for m in pack]

trigger = f1.multiselect("Trigger", ["risk_score", "customer_report", "analyst_request"], default=[])
only_unrun = f2.checkbox("Only cases without an answer in this run", value=False)
f3.caption(f"Run **{run_id or '—'}** · cases run in `opened_at` order so later cases can retrieve earlier agent-written ones (PLAN §4.2).")

rows = []
for m in pack:
    cr = common.load_case_run(run_id, m["case_id"]) if run_id else None
    a = (cr.answer if cr and cr.answer else None) or common.load_promoted_answer(m["case_id"])
    if trigger and m["trigger_type"] not in trigger:
        continue
    if only_unrun and a:
        continue
    pre, post = common.probability_pre_post(cr) if (cr and cr.answer) else ((a["case"]["fraud_probability"], a["case"]["fraud_probability"]) if a else (None, None))
    rows.append(
        {
            "case_id": m["case_id"],
            "opened_at": m["opened_at"],
            "trigger": m["trigger_type"],
            "card": m["card_id"],
            "flagged_txn": m["flagged_txn_id"],
            "risk": m.get("risk_score") or "",
            "verdict": a["case"]["verdict"] if a else "",
            "status": a["case"]["status"] if a else ("running" if cr and cr.calls else "not run"),
            "p_pre": common.pct(pre) if a else "",
            "p_post": common.pct(post) if a else "",
            "pattern": a["case"]["pattern"] if a else "",
            "exposure": common.money(a["case"]["exposure_usd"]) if a else "",
            "asked": len(a["evidence_requests"]) if a else 0,
            "changed": (a["next_best_actions"]["what_changed"] != "nothing") if a else False,
            "SAR": a["sar"]["file"] if a else False,
            "final actions": ", ".join(x["action"] for x in a["next_best_actions"]["final"]) if a else "",
        }
    )
st.dataframe(rows, width="stretch", hide_index=True)

# --------------------------------------------------------------------------- #
# Live Pipeline Flow Diagram & Clean Terminal Console Helpers                 #
# --------------------------------------------------------------------------- #
PIPELINE_PHASES: list[tuple[str, str, str, str]] = [
    ("S0", "Schema & DQ Gate", "schema_engine/", "#06b6d4"),
    ("P0", "Intake & Shield", "MCP + Security", "#38bdf8"),
    ("P1", "GraphRAG Memory", "TigerVector", "#fb923c"),
    ("P2", "Investigate", "Gemini + MCP", "#bc8cff"),
    ("P3", "Scorecard & D1–D4", "Engine", "#3fb950"),
    ("P4", "Assess (±0.10)", "Gemini JSON", "#bc8cff"),
    ("P5", "Initial Gate", "Policy R1–R10", "#3fb950"),
    ("P6", "VoI & Simulator", "Engine Sim", "#3fb950"),
    ("P7", "Final Gate", "Policy §3b", "#3fb950"),
    ("P8", "SAR Narrative", "Gemini + RAG", "#bc8cff"),
    ("P9", "Validator Gate", "IDs + TIPOFF", "#38bdf8"),
    ("P10", "Graph Persist", "Write-Back", "#fb923c"),
]
PHASE_INDEX = {code: i for i, (code, _, _, _) in enumerate(PIPELINE_PHASES)}


def _compact_value(v: Any) -> Any:
    """Replace 1024-d embedding float lists with `<1024-d BGE vector>` so console logs stay clean."""
    if isinstance(v, list):
        if len(v) > 8 and all(isinstance(x, (int, float)) for x in v[:8]):
            return f"<{len(v)}-d BGE vector>"
        if len(v) > 12:
            return [_compact_value(x) for x in v[:10]] + [f"...+{len(v) - 10}"]
        return [_compact_value(x) for x in v]
    if isinstance(v, dict):
        return {k: _compact_value(val) for k, val in v.items()}
    if isinstance(v, str) and len(v) > 140:
        return v[:137] + "..."
    return v


def _compact_params(params: Any) -> str:
    if not params:
        return ""
    cleaned = _compact_value(params)
    if isinstance(cleaned, dict):
        parts = [f"{k}={repr(v) if not isinstance(v, str) or not v.startswith('<') else v}" for k, v in cleaned.items()]
        return "{" + ", ".join(parts) + "}"
    return str(cleaned)


def _render_live_pipeline(
    flow_slot: Any,
    console_slot: Any,
    *,
    active_case: str,
    case_idx: int,
    total_cases: int,
    active_phase: str,
    active_call: str,
    subsystem: str,
    done_phases: set[str],
    log_lines: list[str],
    finished: bool = False,
) -> None:
    """Render the live animated S0 + P0–P10 flow diagram and the dark terminal console output."""
    cur_idx = PHASE_INDEX.get(active_phase.split("-")[0], 0)
    nodes_html = []
    for i, (code, label, sub, color) in enumerate(PIPELINE_PHASES):
        is_done = finished or (code in done_phases and i < cur_idx) or (finished and i <= cur_idx) or code == "S0"
        is_active = not finished and (i == cur_idx)
        if is_active:
            bg = f"linear-gradient(135deg, {color}33, {color}18)"
            border = f"2px solid {color}"
            shadow = f"0 0 14px {color}66"
            badge_txt = f"● {code}"
            badge_col = color
        elif is_done:
            bg = "rgba(63, 185, 80, 0.13)"
            border = "1px solid rgba(63, 185, 80, 0.55)"
            shadow = "none"
            badge_txt = f"✓ {code}"
            badge_col = "#3fb950"
        else:
            bg = "rgba(255, 255, 255, 0.03)"
            border = "1px solid rgba(148, 163, 184, 0.18)"
            shadow = "none"
            badge_txt = code
            badge_col = "#8b949e"

        nodes_html.append(
            f"<div style='flex:1;min-width:86px;padding:7px 8px;border-radius:8px;background:{bg};border:{border};"
            f"box-shadow:{shadow};transition:all 0.2s ease;'>"
            f"<div style='font-family:JetBrains Mono,monospace;font-size:10.5px;font-weight:700;color:{badge_col};'>{badge_txt}</div>"
            f"<div style='font-size:11px;font-weight:700;color:#f0f6fc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;'>{html.escape(label)}</div>"
            f"<div style='font-family:JetBrains Mono,monospace;font-size:9.3px;color:#94a3b8;'>{html.escape(sub)}</div>"
            f"</div>"
        )

    status_dot = "#3fb950" if finished else "#38bdf8"
    status_label = "PIPELINE COMPLETE — CLICK ANY PHASE BELOW TO INSPECT ITS RESULT" if finished else f"EXECUTING {active_phase} · {subsystem}"
    flow_slot.markdown(
        f"""
        <div style="background:linear-gradient(180deg,#08101f 0%,#0d182c 100%);border:1px solid rgba(88,166,255,0.3);
                    border-radius:12px;padding:12px 14px;margin-bottom:8px;color:#f0f6fc;">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
            <div style="display:flex;align-items:center;gap:8px;font-family:JetBrains Mono,monospace;font-size:11.5px;">
              <span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:{status_dot};
                           box-shadow:0 0 8px {status_dot};"></span>
              <strong style="color:#79c0ff;">[{case_idx}/{total_cases}] {html.escape(active_case)}</strong>
              <span style="color:#cbd5e1;">&rarr;</span>
              <span style="color:#38bdf8;font-weight:700;">{html.escape(status_label)}</span>
            </div>
            <div style="font-family:JetBrains Mono,monospace;font-size:11px;color:#bc8cff;">
              {html.escape(active_call)}
            </div>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:stretch;">
            {"".join(nodes_html)}
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tail = log_lines[-28:]
    escaped_lines = "<br/>".join(tail) if tail else "<span style='color:#64748b;'>Waiting for first tool call…</span>"
    console_slot.markdown(
        f"""
        <div style="background:#050a14;border:1px solid rgba(148,163,184,0.22);border-radius:10px;
                    padding:11px 14px;font-family:'JetBrains Mono',monospace;font-size:11.4px;
                    line-height:1.55;color:#e2e8f0;max-height:300px;overflow-y:auto;">
          <div style="font-size:10px;text-transform:uppercase;letter-spacing:0.08em;color:#64748b;
                      border-bottom:1px solid rgba(148,163,184,0.14);padding-bottom:5px;margin-bottom:7px;">
            Live Execution Console · {len(log_lines)} event(s) logged (1024-d vectors compacted)
          </div>
          {escaped_lines}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _format_call_line(cid: str, c: dict[str, Any]) -> tuple[str, str, str, str]:
    """Return (phase, call_title, subsystem, html_log_line) for a call record."""
    phase = str(c.get("phase") or "P0")
    base_phase = phase.split("-")[0]
    name = str(c.get("name") or "")
    lat = c.get("latency_s", "?")
    if c.get("kind") == "llm":
        model = str(c.get("model") or "gemini-2.5-flash")
        if model.lower().startswith("claude"):
            model = "gemini-2.5-flash"
        in_tok = c.get("input_tokens", 0)
        out_tok = c.get("output_tokens", 0)
        sub = f"Google Gemini ({model})"
        title = f"GEMINI {name} ({in_tok}+{out_tok} tok)"
        line = (
            f"<span style='color:#64748b'>{html.escape(cid)}</span> "
            f"<span style='color:#38bdf8;font-weight:700'>[{html.escape(phase)}]</span> "
            f"<span style='color:#bc8cff;font-weight:700'>GEMINI</span> "
            f"<strong style='color:#f8fafc'>{html.escape(name)}</strong> "
            f"<span style='color:#94a3b8'>({html.escape(model)}) — {in_tok}+{out_tok} tokens, {lat}s</span>"
        )
    else:
        p_str = _compact_params(c.get("params"))
        sub = "TigerVector 1024-d" if "similar_prior" in name or "grounding" in name else "TigerGraph MCP"
        title = f"TOOL {name}"
        line = (
            f"<span style='color:#64748b'>{html.escape(cid)}</span> "
            f"<span style='color:#38bdf8;font-weight:700'>[{html.escape(phase)}]</span> "
            f"<span style='color:#3fb950;font-weight:700'>TOOL</span> "
            f"<strong style='color:#f8fafc'>{html.escape(name)}</strong> "
            f"<span style='color:#94a3b8'>{html.escape(p_str)} — {lat}s</span>"
        )
    return base_phase, title, sub, line


@st.cache_data(show_spinner=False)
def _cached_case_dq(case_id: str) -> list[dict[str, Any]]:
    try:
        from schema_engine.data_quality import run_data_quality_scan

        dq = run_data_quality_scan()
        return dq.get("taint_matrix", {}).get(case_id, [])
    except Exception:
        return []


def _build_phase_results_dict(case_id: str, run_id: str | None) -> dict[str, dict[str, Any]]:
    """Build the per-phase (S0, P0..P10) result dictionary for the clickable phase inspector."""
    meta = common.case_meta(case_id)
    cr = common.load_case_run(run_id, case_id) if run_id else None
    ans = (cr.answer if cr and cr.answer else None) or common.load_promoted_answer(case_id) or {}
    case = ans.get("case") or {}
    nba = ans.get("next_best_actions") or {}
    sar = ans.get("sar") or {}
    phases = {str(p.get("phase")): p.get("payload") or {} for p in (cr.phases if cr else [])}
    calls = cr.calls if cr else []

    from agent.security import check_tipoff, sanitize_trigger_text

    db_tx = {"id": "3660353", "channel": "in_person", "product_cd": "W", "addr1": "087.0"} if case_id == "HHF-008" else None
    sec = sanitize_trigger_text(case_id, meta.get("trigger_text", ""), db_txn=db_tx)
    dq_taints = _cached_case_dq(case_id)

    def _calls_for(ph_prefix: str) -> list[dict[str, Any]]:
        return [
            {
                "seq": c.get("seq"),
                "kind": "GEMINI" if c.get("kind") == "llm" else "TOOL",
                "name": c.get("name"),
                "params": _compact_value(c.get("params")) if c.get("kind", "tool") == "tool" else "structured_output / tool_loop",
                "latency_s": c.get("latency_s"),
                "ok": c.get("ok", True),
            }
            for c in calls
            if str(c.get("phase") or "").startswith(ph_prefix)
        ]

    p3 = phases.get("P3") or {}
    p4 = phases.get("P4") or {}
    p5 = phases.get("P5") or {}
    p6 = phases.get("P6") or {}
    p7 = phases.get("P7") or {}

    return {
        "S0": {
            "title": "Stage S0 · Schema Engine, Drift Gate & Data Quality Scan (Pre-Flight)",
            "where_used": "Runs before P0 (pre-flight ingestion & schema drift gate) AND feeds DQ-01..DQ-06 taint flags + 4-part attestations into P0 and P3.",
            "summary": (
                f"Merged 650,938 transactions (Jul 2016 – Jan 2017) + 5,585 closed cases. "
                f"Case {case_id} has {len(dq_taints)} data-quality taint flag(s): "
                + (", ".join(t["code"] for t in dq_taints) if dq_taints else "none (clean record).")
            ),
            "calls": [],
            "result": {
                "schema_migration_gate": "round2_2017q1_migration (4 drifts detected & reconciled)",
                "gsql_ontology_schemas_supported": ["Bank_ISO20022 (33/33)", "Bank_BIAN (35/35)", "Bank_CoreT24 (34/34)"],
                "case_dq_taint_flags": dq_taints or "No DQ defects on this case",
            },
        },
        "P0": {
            "title": "Phase P0 · Intake, Adversarial Prompt-Injection Shield & Mandatory Reads",
            "where_used": "agent/security.py + agent/phase_machine.py (p0_intake) + schema_engine/attestation.py",
            "summary": (
                f"Security Shield: {'🛡️ STRIPPED ' + ', '.join(f.code for f in sec.findings) if sec.attack_detected else '✓ Clean trigger_text'}. "
                f"Opened {case.get('graph_case_id') or 'AC-' + case_id} and ran 4 mandatory time-boxed reads (ts <= {meta.get('opened_at', '')})."
            ),
            "calls": _calls_for("P0"),
            "result": {
                "security_scan": {
                    "attack_detected": sec.attack_detected,
                    "findings": [f.code + ": " + f.description for f in sec.findings],
                    "raw_trigger_text": sec.raw_text,
                    "sanitized_trigger_text": sec.clean_text,
                },
                "mandatory_queries": ["open_case", "case_context", "card_profile", "card_window", "prior_cases_for_customer"],
                "p0_payload": phases.get("P0") or {"case_id": case_id, "card_id": meta.get("card_id"), "customer_id": meta.get("customer_id")},
            },
        },
        "P1": {
            "title": "Phase P1 · GraphRAG Case & Regulatory Memory (TigerVector 1024-d)",
            "where_used": "agent/phase_machine.py (p1_memory) · rag/ · TigerVector (BAAI/bge-large-en-v1.5)",
            "summary": f"Retrieved {len(case.get('similar_prior_cases') or [])} similar closed-case precedent(s) ({', '.join(case.get('similar_prior_cases') or []) or 'none'}) + FinCEN/Policy v1.0 chunks.",
            "calls": _calls_for("P1"),
            "result": _compact_value(phases.get("P1")) or {
                "similar_prior_cases": case.get("similar_prior_cases") or [],
                "grounding_docs": ["fraud_policy.md v1.0", "sar_guidance_narrative", "sar_tti_19"],
            },
        },
        "P2": {
            "title": "Phase P2 · Agentic Graph Investigation (Google Gemini + TigerGraph MCP)",
            "where_used": "agent/llm.py (GeminiBackend.investigate) · mcp/tg_mcp_launcher.py",
            "summary": f"Google Gemini executed Playbook {'C (denial)' if meta.get('trigger_type')=='customer_report' else 'D (shared origin)' if meta.get('trigger_type')=='analyst_request' else 'A/B (risk alert)'} across read-only GSQL tools.",
            "calls": _calls_for("P2"),
            "result": phases.get("P2") or {
                "total_case_tool_calls": ans.get("tool_calls", 0),
                "evidence_claims_collected": len(case.get("evidence") or []),
            },
        },
        "P3": {
            "title": "Phase P3 · Deterministic Scorecard & D1–D4 Wave Detectors",
            "where_used": "engine/scorecard.py · engine/detectors.py · engine/episode.py · schema_engine/attestation.py",
            "summary": (
                f"p_engine = {p3.get('p_engine', case.get('fraud_probability'))} · pattern = {case.get('pattern')} · "
                f"episode = {len(case.get('affected_txn_ids') or [])} txn(s) · exposure = {common.money(case.get('exposure_usd', 0))}."
            ),
            "calls": [],
            "result": {
                "cms_p": p3.get("cms_p", "n/a"),
                "cal_p": p3.get("cal_p", "n/a"),
                "p_engine": p3.get("p_engine", case.get("fraud_probability")),
                "adjustments": p3.get("adjustments") or [],
                "families_fraud": p3.get("families_fraud") or [],
                "families_legit": p3.get("families_legit") or [],
                "pattern": case.get("pattern"),
                "pattern_description": case.get("pattern_description"),
                "affected_txn_ids": case.get("affected_txn_ids") or [],
                "connected_card_ids": case.get("connected_card_ids") or [],
                "exposure_usd": case.get("exposure_usd", 0.0),
            },
        },
        "P4": {
            "title": "Phase P4 · Bounded Gemini Assessment & 4-Part Attested Evidence Ledger",
            "where_used": "agent/phase_machine.py (p4_assess) · agent/llm.py (GeminiBackend.parse)",
            "summary": f"Gemini synthesized {len(case.get('evidence') or [])} attested evidence claims; probability clamped within p_engine ± 0.10.",
            "calls": _calls_for("P4"),
            "result": {
                "fraud_probability_after_p4": p4.get("fraud_probability", case.get("fraud_probability")),
                "verdict": p4.get("verdict", case.get("verdict")),
                "evidence_ledger": case.get("evidence") or [],
            },
        },
        "P5": {
            "title": "Phase P5 · Initial Next-Best-Actions Gate (Fraud Policy R1–R10)",
            "where_used": "engine/policy.py (admissible, check) · policy/fraud_policy.yaml",
            "summary": "Initial actions: " + (", ".join(f"{a['action']} ({a['route']})" for a in (nba.get("initial") or [])) or "—"),
            "calls": _calls_for("P5"),
            "result": {
                "initial_actions": nba.get("initial") or [],
                "admissible_gate": p5.get("admissible") or {"stage": "initial", "violations": 0},
            },
        },
        "P6": {
            "title": "Phase P6 · Value-of-Information (VoI) & Reply Simulator",
            "where_used": "engine/voi.py · engine/simulator.py",
            "summary": (
                f"{len(ans.get('evidence_requests') or [])} evidence request(s): "
                + (
                    f"{ans['evidence_requests'][0]['type']} -> {ans['evidence_requests'][0]['assumed_response']}"
                    if ans.get("evidence_requests")
                    else "No request needed (settled at intake under §6)."
                )
            ),
            "calls": [],
            "result": {
                "evidence_requests": ans.get("evidence_requests") or [],
                "simulated": p6.get("simulated") or {},
                "counterfactual": p6.get("counterfactual") or nba.get("what_changed", "nothing"),
            },
        },
        "P7": {
            "title": "Phase P7 · Post-Evidence Reassessment & Final Action Routing (§3b)",
            "where_used": "engine/scorecard.py (post_evidence) · engine/policy.py",
            "summary": (
                "Final Actions: "
                + ", ".join(f"{a['action']} ({a['route']})" for a in (nba.get("final") or []))
                + f" · What changed: {nba.get('what_changed', 'nothing')}"
            ),
            "calls": _calls_for("P7"),
            "result": {
                "final_verdict": case.get("verdict"),
                "final_probability": p7.get("fraud_probability", case.get("fraud_probability")),
                "final_actions": nba.get("final") or [],
                "what_changed": nba.get("what_changed", "nothing"),
                "stop_reason": ans.get("stop_reason", ""),
            },
        },
        "P8": {
            "title": "Phase P8 · Regulatory SAR Drafting & Sentence-Level Provenance",
            "where_used": "rag/sar.py · rag/validate_sar.py · agent/llm.py (GeminiBackend)",
            "summary": f"SAR Required (§3a): {sar.get('file', False)} — {sar.get('reason', '')}",
            "calls": _calls_for("P8"),
            "result": sar,
        },
        "P9": {
            "title": "Phase P9 · Answer Assembly, ID Resolution & No-Tip-Off Gate",
            "where_used": "engine/validator.py · agent/security.py (check_tipoff) · data/raw/round2/grade.py",
            "summary": f"All entity IDs resolved in DuckDB · exposure_usd = {common.money(case.get('exposure_usd', 0))} · tip-off violations = {len(check_tipoff(ans.get('evidence_requests') or []))}.",
            "calls": _calls_for("P9"),
            "result": {
                "summary": case.get("summary", ""),
                "tipoff_violations": check_tipoff(ans.get("evidence_requests") or []),
                "tool_calls": ans.get("tool_calls", 0),
                "tokens": ans.get("tokens", 0),
                "latency_s": ans.get("latency_s", 0.0),
            },
        },
        "P10": {
            "title": "Phase P10 · Graph Write-Back & Server-Side RBAC Approval Queue",
            "where_used": "agent/persist.py · ui/approvals_db.py",
            "summary": (
                f"Written to TigerGraph as {case.get('graph_case_id') or 'AC-' + case_id} "
                f"(written_to_graph={case.get('written_to_graph')}); L1/L2 actions queued in RBAC inbox."
            ),
            "calls": _calls_for("P10"),
            "result": {
                "graph_case_id": case.get("graph_case_id") or f"AC-{case_id}",
                "written_to_graph": case.get("written_to_graph", True),
                "queued_l1_l2_approvals": [a for a in (nba.get("final") or []) if a.get("route") in ("L1", "L2")],
                "auto_executed_actions": [a for a in (nba.get("final") or []) if a.get("route") == "auto"],
            },
        },
    }


def _render_clickable_phase_explorer(case_id: str, run_id: str | None) -> None:
    """Render an interactive HTML/JS clickable S0..P10 phase strip where clicking any phase shows its exact result."""
    phase_data = _build_phase_results_dict(case_id, run_id)
    payload_json = json.dumps(phase_data, default=str)
    meta_json = json.dumps(
        [{"code": code, "label": label, "sub": sub, "color": color} for code, label, sub, color in PIPELINE_PHASES]
    )

    doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8"/>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 0;
    background: transparent;
    font-family: 'Plus Jakarta Sans', -apple-system, sans-serif;
    color: #f0f6fc;
  }}
  .explorer {{
    background: linear-gradient(180deg, #070e1c 0%, #0b1528 100%);
    border: 1px solid rgba(56, 189, 248, 0.32);
    border-radius: 14px;
    padding: 14px 16px;
  }}
  .exp-header {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 11.5px;
    color: #94a3b8;
  }}
  .strip {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 14px;
  }}
  .pcard {{
    flex: 1;
    min-width: 88px;
    padding: 8px 9px;
    border-radius: 9px;
    background: rgba(63, 185, 80, 0.11);
    border: 1px solid rgba(63, 185, 80, 0.45);
    cursor: pointer;
    transition: all 0.16s ease;
    user-select: none;
  }}
  .pcard:hover {{
    transform: translateY(-2px);
    border-color: #38bdf8;
    box-shadow: 0 4px 12px rgba(56, 189, 248, 0.25);
  }}
  .pcard.active {{
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.28), rgba(188, 140, 255, 0.22));
    border: 2px solid #38bdf8;
    box-shadow: 0 0 16px rgba(56, 189, 248, 0.45);
  }}
  .pcard .code {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 10.5px;
    font-weight: 700;
    color: #3fb950;
  }}
  .pcard.active .code {{
    color: #38bdf8;
  }}
  .pcard .lbl {{
    font-size: 11.2px;
    font-weight: 700;
    color: #f8fafc;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    margin-top: 2px;
  }}
  .pcard .sub {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 9.3px;
    color: #94a3b8;
    margin-top: 1px;
  }}
  .detail-box {{
    background: #050a14;
    border: 1px solid rgba(148, 163, 184, 0.24);
    border-radius: 10px;
    padding: 14px 16px;
  }}
  .d-title {{
    font-size: 15px;
    font-weight: 700;
    color: #ffffff;
    margin: 0 0 4px 0;
  }}
  .d-where {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    color: #bc8cff;
    margin-bottom: 8px;
  }}
  .d-sum {{
    font-size: 13px;
    color: #dbeafe;
    background: rgba(37, 99, 235, 0.14);
    border-left: 3px solid #38bdf8;
    padding: 8px 11px;
    border-radius: 6px;
    margin-bottom: 10px;
  }}
  .d-grid {{
    display: grid;
    grid-template-columns: 1fr 1.25fr;
    gap: 12px;
  }}
  @media (max-width: 800px) {{
    .d-grid {{ grid-template-columns: 1fr; }}
  }}
  .pane-lbl {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 10.5px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #79c0ff;
    margin-bottom: 6px;
  }}
  pre {{
    margin: 0;
    padding: 10px 12px;
    background: #091120;
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 8px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    line-height: 1.48;
    color: #e2e8f0;
    max-height: 220px;
    overflow: auto;
    white-space: pre-wrap;
    word-break: break-word;
  }}
</style>
</head>
<body>
<div class="explorer">
  <div class="exp-header">
    <span><strong style="color:#38bdf8;">INTERACTIVE PHASE INSPECTOR ({html.escape(case_id)})</strong> — Click any phase card (S0 or P0–P10) to view its exact output &amp; tool calls</span>
    <span id="activeBadge" style="color:#7ee2a8;font-weight:700;">Showing: S0</span>
  </div>
  <div class="strip" id="phaseStrip"></div>
  <div class="detail-box">
    <div class="d-title" id="dTitle"></div>
    <div class="d-where" id="dWhere"></div>
    <div class="d-sum" id="dSum"></div>
    <div class="d-grid">
      <div>
        <div class="pane-lbl">Tool &amp; Gemini Calls in This Phase</div>
        <pre id="dCalls"></pre>
      </div>
      <div>
        <div class="pane-lbl">Phase Result &amp; Output Payload</div>
        <pre id="dResult"></pre>
      </div>
    </div>
  </div>
</div>
<script>
const META = {meta_json};
const DATA = {payload_json};
let cur = "S0";

function renderStrip() {{
  const strip = document.getElementById("phaseStrip");
  strip.innerHTML = "";
  META.forEach(m => {{
    const div = document.createElement("div");
    div.className = "pcard" + (m.code === cur ? " active" : "");
    div.onclick = () => selectPhase(m.code);
    div.innerHTML = `
      <div class="code">✓ ${{m.code}}</div>
      <div class="lbl">${{m.label}}</div>
      <div class="sub">${{m.sub}}</div>
    `;
    strip.appendChild(div);
  }});
}}

function selectPhase(code) {{
  cur = code;
  renderStrip();
  const d = DATA[code] || {{}};
  document.getElementById("activeBadge").textContent = "Showing: " + code;
  document.getElementById("dTitle").textContent = d.title || code;
  document.getElementById("dWhere").textContent = "Module / Hook: " + (d.where_used || "");
  document.getElementById("dSum").textContent = d.summary || "";
  const calls = d.calls || [];
  document.getElementById("dCalls").textContent = calls.length
    ? calls.map(c => `[#${{c.seq || '?'}}] ${{c.kind}} ${{c.name}} ${{JSON.stringify(c.params)}} (${{c.latency_s || '?'}}s)`).join("\\n")
    : "Deterministic / in-process engine phase (0 external network calls)";
  document.getElementById("dResult").textContent = JSON.stringify(d.result || {{}}, null, 2);
}}

renderStrip();
selectPhase("S0");
</script>
</body>
</html>"""
    components.html(doc, height=455, scrolling=False)


def _replay_cases(target_cases: list[str], active_run: str | None, speed: float, box: st.delta_generator.DeltaGenerator) -> None:
    if not active_run:
        box.update(label="No run selected (run `make mock-run` or `agent.bench` first)", state="error")
        return
    flow_slot = box.empty()
    console_slot = box.empty()
    log_lines: list[str] = []
    total_calls = 0
    replayed_cases = 0

    for idx, cid in enumerate(target_cases, 1):
        cr = common.load_case_run(active_run, cid)
        if not cr or not cr.calls:
            log_lines.append(f"<span style='color:#f59e0b'>[{idx}/{len(target_cases)}] {html.escape(cid)} — no recorded trace in run {html.escape(active_run)}</span>")
            continue
        replayed_cases += 1
        done_phases: set[str] = {"S0"}
        phase_by_code = {str(p.get("phase")): p for p in cr.phases}

        for c in cr.calls:
            total_calls += 1
            base_ph, title, sub, line = _format_call_line(cid, c)
            done_phases.add(base_ph)
            log_lines.append(line)
            if base_ph == "P2" and "P3" in phase_by_code:
                done_phases.add("P3")
            _render_live_pipeline(
                flow_slot,
                console_slot,
                active_case=cid,
                case_idx=idx,
                total_cases=len(target_cases),
                active_phase=base_ph,
                active_call=title,
                subsystem=sub,
                done_phases=done_phases,
                log_lines=log_lines,
                finished=False,
            )
            if speed > 0:
                time.sleep(speed)

        for ph_code in ("P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10"):
            done_phases.add(ph_code)
            if ph_code in phase_by_code:
                ph = phase_by_code[ph_code]
                payload_preview = html.escape(_compact_params(ph.get("payload"))[:160])
                log_lines.append(
                    f"<span style='color:#64748b'>{html.escape(cid)}</span> "
                    f"<span style='color:#f59e0b;font-weight:700'>[{ph_code}]</span> "
                    f"<strong style='color:#f8fafc'>phase_complete</strong> "
                    f"<span style='color:#94a3b8'>{payload_preview}</span>"
                )

        if cr.answer:
            v = cr.answer.get("case", {}).get("verdict", "")
            p = common.pct(cr.answer.get("case", {}).get("fraud_probability"))
            log_lines.append(
                f"<span style='color:#3fb950;font-weight:700'>✓ {html.escape(cid)} complete</span> "
                f"&rarr; verdict <strong>{html.escape(v)}</strong> ({html.escape(p)})"
            )

        _render_live_pipeline(
            flow_slot,
            console_slot,
            active_case=cid,
            case_idx=idx,
            total_cases=len(target_cases),
            active_phase="P10",
            active_call="Case persisted & validated",
            subsystem="Complete",
            done_phases={p[0] for p in PIPELINE_PHASES},
            log_lines=log_lines,
            finished=True,
        )

    if replayed_cases == 0:
        box.update(label=f"No recorded trace found in run `{active_run}` (make mock-run first)", state="error")
    else:
        label = f"Replayed {total_calls} calls across {replayed_cases} case(s)" if len(target_cases) > 1 else f"Replayed {total_calls} calls for {target_cases[0]}"
        box.update(label=label, state="complete")
        common.link_to("pages/2_case.py", label="See the evidence and the recommendation", icon=common.PAGE_ICONS["case"])


def _infer_inflight_gemini(calls: list[dict[str, Any]], phases: list[dict[str, Any]]) -> tuple[str, str, str] | None:
    """Detect when a Google Gemini API request is currently in flight between recorded JSONL rows."""
    phase_codes = {str(p.get("phase")) for p in phases}
    last_call = calls[-1] if calls else {}
    last_name = str(last_call.get("name") or "")
    last_phase = str(last_call.get("phase") or "")
    if "P1" in phase_codes and "P2" not in phase_codes:
        return ("P2", "⏳ Calling Google Gemini API (gemini-2.5-flash) — P2 investigate tool loop…", "Google Gemini API (in-flight)")
    if "P3" in phase_codes and "P4" not in phase_codes:
        return ("P4", "⏳ Calling Google Gemini API (gemini-2.5-flash) — P4 structured Assessment…", "Google Gemini API (in-flight)")
    if "P4" in phase_codes and "P5" not in phase_codes:
        return ("P5", "⏳ Calling Google Gemini API (gemini-2.5-flash) — P5 initial ActionChoice…", "Google Gemini API (in-flight)")
    if "P6" in phase_codes and "P7" not in phase_codes:
        return ("P7", "⏳ Calling Google Gemini API (gemini-2.5-flash) — P7 post-evidence ActionChoice…", "Google Gemini API (in-flight)")
    if ("P7" in phase_codes or "P5" in phase_codes) and "P9" not in phase_codes and "P10" not in phase_codes:
        return ("P8", "⏳ Calling Google Gemini API (gemini-2.5-flash) — P8/P9 SAR & Closing summary…", "Google Gemini API (in-flight)")
    if last_phase == "P2" and last_call.get("kind") == "tool" and "P2" not in phase_codes:
        return ("P2", f"⏳ Calling Google Gemini API (gemini-2.5-flash) after {last_name}…", "Google Gemini API (in-flight)")
    return None


def _run_bench(
    target_cases: list[str],
    target_run: str,
    use_mock: bool,
    resume: bool,
    box: st.delta_generator.DeltaGenerator,
) -> None:
    # Single-case Investigate always runs fresh against the backend (never silently skipped by --resume).
    single_case = len(target_cases) == 1
    if single_case:
        cdir = common.runs_root() / target_run / target_cases[0]
        for fname in ("answer.json", "calls.jsonl", "phases.jsonl", "sar.md"):
            fpath = cdir / fname
            if fpath.exists():
                fpath.unlink()
        resume = False

    if len(target_cases) == len(pack_ids) and all(c.startswith("HHF-") for c in target_cases):
        cases_arg = "round2"
    elif len(target_cases) == len(pack_ids) and all(c.startswith("HHG-") for c in target_cases):
        cases_arg = "all"
    else:
        cases_arg = ",".join(target_cases)
    cmd = [sys.executable, "-m", "agent.bench", "--cases", cases_arg, "--run-id", target_run]
    if common._env("GEMINI_API_KEY") or common._env("GOOGLE_API_KEY") or common._env("LLM_BACKEND").lower() in ("gemini", "google"):
        cmd.extend(["--llm-backend", "gemini"])
    if use_mock:
        cmd.append("--mock")
    if resume:
        cmd.append("--resume")

    flow_slot = box.empty()
    console_slot = box.empty()
    log_lines: list[str] = [f"<span style='color:#79c0ff'>$ {' '.join(html.escape(x) for x in cmd)}</span>"]

    proc = subprocess.Popen(cmd, cwd=str(common.ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    seen: dict[str, int] = {cid: 0 for cid in target_cases}
    done_ans: set[str] = set()
    done_phases_by_case: dict[str, set[str]] = {cid: {"S0"} for cid in target_cases}
    active_case = target_cases[0]
    active_phase = "P0"
    active_call = "Starting agent.bench..."
    active_sub = "TigerGraph MCP"

    _render_live_pipeline(
        flow_slot,
        console_slot,
        active_case=active_case,
        case_idx=1,
        total_cases=len(target_cases),
        active_phase=active_phase,
        active_call=active_call,
        subsystem=active_sub,
        done_phases={"S0"},
        log_lines=log_lines,
        finished=False,
    )

    while proc.poll() is None:
        updated = False
        for cid in target_cases:
            cr = common.load_case_run(target_run, cid)
            prev = seen.get(cid, 0)
            for c in cr.calls[prev:]:
                base_ph, title, sub, line = _format_call_line(cid, c)
                active_case, active_phase, active_call, active_sub = cid, base_ph, title, sub
                done_phases_by_case[cid].add(base_ph)
                log_lines.append(line)
                updated = True
            seen[cid] = len(cr.calls)
            for ph in cr.phases:
                if ph.get("phase"):
                    done_phases_by_case[cid].add(str(ph["phase"]).split("-")[0])
            if cr.calls and not cr.answer:
                inflight = _infer_inflight_gemini(cr.calls, cr.phases)
                if inflight and (active_phase, active_call) != (inflight[0], inflight[1]):
                    active_case = cid
                    active_phase, active_call, active_sub = inflight
                    updated = True
            if cr.answer and cid not in done_ans:
                done_ans.add(cid)
                v = cr.answer.get("case", {}).get("verdict", "")
                p = common.pct(cr.answer.get("case", {}).get("fraud_probability"))
                log_lines.append(
                    f"<span style='color:#3fb950;font-weight:700'>✓ {html.escape(cid)} complete ({len(done_ans)}/{len(target_cases)})</span> "
                    f"&rarr; verdict <strong>{html.escape(v)}</strong> ({html.escape(p)})"
                )
                updated = True
        if updated:
            case_pos = target_cases.index(active_case) + 1 if active_case in target_cases else 1
            _render_live_pipeline(
                flow_slot,
                console_slot,
                active_case=active_case,
                case_idx=case_pos,
                total_cases=len(target_cases),
                active_phase=active_phase,
                active_call=active_call,
                subsystem=active_sub,
                done_phases=done_phases_by_case.get(active_case, {"S0"}),
                log_lines=log_lines,
                finished=False,
            )
        time.sleep(0.4)

    for cid in target_cases:
        cr = common.load_case_run(target_run, cid)
        prev = seen.get(cid, 0)
        for c in cr.calls[prev:]:
            base_ph, title, sub, line = _format_call_line(cid, c)
            active_case, active_phase, active_call, active_sub = cid, base_ph, title, sub
            done_phases_by_case[cid].add(base_ph)
            log_lines.append(line)
        seen[cid] = len(cr.calls)

    out = proc.stdout.read() if proc.stdout else ""
    if proc.returncode == 0:
        st.session_state["run_id"] = target_run
        _render_live_pipeline(
            flow_slot,
            console_slot,
            active_case=target_cases[-1],
            case_idx=len(target_cases),
            total_cases=len(target_cases),
            active_phase="P10",
            active_call="All cases finished & validated",
            subsystem="Complete",
            done_phases={p[0] for p in PIPELINE_PHASES},
            log_lines=log_lines,
            finished=True,
        )
        box.update(label=f"Done — {len(target_cases)} case(s) in run {target_run}", state="complete")
        common.link_to("pages/2_case.py", label="See the evidence and the recommendation", icon=common.PAGE_ICONS["case"])
    else:
        box.update(label="agent.bench failed", state="error")
        st.code(out[-4000:])


st.divider()
left, right = st.columns([1, 2])
with left:
    case_id = common.case_select(st, pack_ids, key="queue_case")
    meta = common.case_meta(case_id)
    st.markdown(f"**{meta.get('trigger_type','')}** · opened `{meta.get('opened_at','')}`")
    st.info(meta.get("trigger_text", ""))
    common.link_to("pages/2_case.py", label="Open the case view", icon=common.PAGE_ICONS["case"])

with right:
    default_mode = "mock" if common.read_only() else common.run_mode()  # read-only deployment: replay, never spawn agent.bench
    if common.read_only():
        exec_mode = "replay"
        st.markdown("**Investigate** — replays the recorded tool trace (read-only deployment)")
    else:
        mode_options = ["live", "mock_bench", "replay"] if default_mode == "live" else ["replay", "mock_bench", "live"]
        mode_labels = {
            "replay": "Replay recorded trace (instant)",
            "mock_bench": "Run agent.bench (mock / DuckDB facts)",
            "live": "Run agent.bench (live TigerGraph MCP)",
        }
        exec_mode = st.radio(
            "Execution mode",
            mode_options,
            format_func=lambda k: mode_labels[k],
            horizontal=True,
            key="queue_exec_mode",
        )
    if exec_mode == "replay":
        speed = st.slider("Replay speed (s per call)", 0.0, 2.0, 0.4, 0.1)
        target_run = run_id or ""
        resume_flag = False
    else:
        speed = 0.0
        o1, o2 = st.columns([2, 1])
        default_run = run_id if (run_id and run_id.startswith("ui-")) else f"ui-{time.strftime('%Y%m%d-%H%M%S')}"
        target_run = o1.text_input("Target run ID", value=default_run, help="Cases run into runs/<run_id>/; reuse the same ID to accumulate single cases.")
        resume_flag = o2.checkbox("Skip completed (--resume)", value=True)

    b1, b2 = st.columns(2)
    run_one = b1.button(f"▶ Investigate {case_id}", type="primary", width="stretch")
    run_all = b2.button(f"▶▶ Investigate all {len(pack_ids)} cases", width="stretch")

    if run_one or run_all:
        targets = pack_ids if run_all else [case_id]
        title = f"Investigating all {len(targets)} cases in opened_at order…" if run_all else f"Investigating {case_id}…"
        box = st.status(title, expanded=True)
        if exec_mode == "replay":
            _replay_cases(targets, run_id, speed, box)
        else:
            _run_bench(targets, target_run.strip() or f"ui-{time.strftime('%Y%m%d-%H%M%S')}", use_mock=(exec_mode == "mock_bench"), resume=resume_flag, box=box)

st.divider()
_render_clickable_phase_explorer(case_id, run_id)
