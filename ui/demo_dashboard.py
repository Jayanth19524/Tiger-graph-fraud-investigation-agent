"""ui/demo_dashboard.py — Mission Control: 3-panel live fraud demo dashboard."""
from __future__ import annotations
import json
import sys
import time
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))

from demo import queue as q


# ── helpers ──────────────────────────────────────────────────────────────────

def _status_badge(status: str) -> str:
    return {"queued": "🟡", "investigating": "🔵 Investigating...", "done": "✅"}.get(status, status)


def _verdict_color(verdict: str | None) -> str:
    if verdict == "fraud":
        return "#f85149"
    if verdict == "legitimate":
        return "#3fb950"
    return "#8b949e"


def _render_graph_html(graph_nodes: list[str]) -> str:
    try:
        from pyvis.network import Network
    except ImportError:
        return "<p style='color:#8b949e;padding:8px'>Install pyvis: uv add pyvis</p>"

    net = Network(height="280px", width="100%", bgcolor="#0d1117", font_color="#c9d1d9")
    net.toggle_physics(True)
    colors = {"C": "#58a6ff", "DEV": "#f0883e", "TX": "#8b949e", "ATM": "#bc8cff"}
    for node_id in graph_nodes:
        prefix = node_id.split("-")[0]
        net.add_node(node_id, label=node_id[:10], color=colors.get(prefix, "#8b949e"), size=18)
    for node_id in graph_nodes:
        if node_id.startswith(("TX", "ATM")):
            for other in graph_nodes:
                if other.startswith("C"):
                    net.add_edge(other, node_id, color="#30363d")
        if node_id.startswith("DEV"):
            for other in graph_nodes:
                if other.startswith("C"):
                    net.add_edge(other, node_id, color="#f0883e", width=2)
    return net.generate_html()


# ── page ─────────────────────────────────────────────────────────────────────

def show():
    st.set_page_config(
        page_title="Fraud Demo — Mission Control",
        layout="wide",
        page_icon="🚨",
    )
    st.markdown(
        "<style>.stApp{background:#0d1117}.block-container{padding-top:.5rem}</style>",
        unsafe_allow_html=True,
    )
    st.markdown("### 🔴 LIVE — Fraud Investigation Mission Control")

    submissions = q.all_submissions()
    investigations = q.all_investigations()
    inv_by_sub = {inv["submission_id"]: inv for inv in investigations}
    active_sub = next((s for s in submissions if s["status"] == "investigating"), None)
    pending_fraud = q.latest_fraud_investigation()
    # Panel 2 shows the pending fraud alert first; falls back to latest completed
    featured_inv = pending_fraud if pending_fraud else (investigations[0] if investigations else None)
    latest_inv = investigations[0] if investigations else None

    col1, col2, col3 = st.columns([1, 1.2, 1])

    # ── Panel 1: Live transaction feed ────────────────────────────────────────
    with col1:
        st.markdown("**📡 Live Transactions**")
        if not submissions:
            st.caption("Waiting for the first submission…")
        for sub in submissions[:12]:
            inv = inv_by_sub.get(sub["id"])
            verdict_html = ""
            if inv:
                color = _verdict_color(inv["verdict"])
                label = inv["verdict"].upper() if inv["verdict"] else ""
                verdict_html = f"<span style='color:{color};font-size:10px;font-weight:bold'>{label}</span>"
            badge = _status_badge(sub["status"])
            st.markdown(
                f"<div style='background:#161b22;border-radius:6px;padding:8px 10px;margin-bottom:5px'>"
                f"<b style='color:#f0f6fc'>{sub['name']}</b>&nbsp;"
                f"<span style='color:#8b949e;font-size:11px'>₹{sub['amount_usd']:.0f} · {sub['merchant']}</span><br>"
                f"<span style='color:#8b949e;font-size:10px'>****{sub['card_last4']}</span>&nbsp;"
                f"{badge}&nbsp;{verdict_html}"
                f"</div>",
                unsafe_allow_html=True,
            )

    # ── Panel 2: Agent investigation ──────────────────────────────────────────
    with col2:
        st.markdown("**🤖 Agent Investigation**")
        if active_sub:
            st.info(f"Investigating **{active_sub['name']}**'s transaction…")
        elif featured_inv:
            color = _verdict_color(featured_inv["verdict"])
            verdict_label = "🚨 FRAUD DETECTED" if featured_inv["verdict"] == "fraud" else "✅ LEGITIMATE"
            st.markdown(
                f"<div style='background:#161b22;border-radius:8px;padding:14px'>"
                f"<div style='color:{color};font-weight:bold;font-size:1.1rem'>{verdict_label}</div>"
                f"<div style='color:#8b949e;font-size:12px;margin-top:4px'>{featured_inv['headline']}</div>"
                f"<hr style='border-color:#30363d;margin:8px 0'>"
                f"<div style='color:#c9d1d9;font-size:13px'>{featured_inv['description']}</div>"
                f"<div style='margin-top:8px;color:#8b949e;font-size:11px'>"
                f"Pattern: <b style='color:#f0883e'>{featured_inv['pattern']}</b> &nbsp;·&nbsp; "
                f"Exposure: <b style='color:#f85149'>₹{featured_inv['exposure_usd']:,.0f}</b>"
                f"</div></div>",
                unsafe_allow_html=True,
            )
        else:
            st.caption("No investigations yet.")

    # ── Panel 3: Graph ────────────────────────────────────────────────────────
    with col3:
        st.markdown("**⬡ Graph**")
        if latest_inv:
            raw = latest_inv.get("graph_nodes", "[]")
            nodes = json.loads(raw) if isinstance(raw, str) else raw
            html = _render_graph_html(nodes)
            st.components.v1.html(html, height=290, scrolling=False)
        else:
            st.caption("Graph appears here when investigation starts.")

    # ── Analyst inbox ─────────────────────────────────────────────────────────
    pending = q.latest_fraud_investigation()
    if pending:
        st.markdown("---")
        st.markdown(
            f"<div style='background:#1c0a0a;border:2px solid #f85149;"
            f"border-radius:8px;padding:16px;margin-bottom:12px'>"
            f"<div style='color:#f85149;font-size:1.15rem;font-weight:bold'>"
            f"🚨 ANALYST ALERT — Action Required</div>"
            f"<div style='color:#f0f6fc;margin-top:6px'>{pending['headline']}</div>"
            f"<div style='color:#8b949e;font-size:12px;margin-top:4px'>"
            f"Pattern: <b>{pending['pattern']}</b> &nbsp;·&nbsp; "
            f"Exposure: <b style='color:#f85149'>₹{pending['exposure_usd']:,.0f}</b>"
            f"</div></div>",
            unsafe_allow_html=True,
        )
        ca, cb, cc = st.columns(3)
        with ca:
            if st.button("🚫 BLOCK CARD", type="primary", use_container_width=True):
                q.record_analyst_decision(pending["id"], "BLOCK")
                st.success("Card blocked.")
                st.rerun()
        with cb:
            if st.button("📋 FILE SAR", use_container_width=True):
                q.record_analyst_decision(pending["id"], "FILE_SAR")
                st.success("SAR filed.")
                st.rerun()
        with cc:
            if st.button("✅ Close — No Fraud", use_container_width=True):
                q.record_analyst_decision(pending["id"], "CLOSE_NO_FRAUD")
                st.success("Case closed.")
                st.rerun()

    time.sleep(2)
    st.rerun()


if __name__ == "__main__":
    show()
