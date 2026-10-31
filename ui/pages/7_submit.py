"""Be the Fraudster — audience transaction submission form."""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from demo import queue as q
from demo.scenarios import pick_scenario

st.set_page_config(page_title="Submit Transaction", page_icon="🕵️", layout="centered")
st.markdown(
    "<style>.stApp{background:#0d1117}.block-container{padding-top:1.5rem}</style>",
    unsafe_allow_html=True,
)

st.markdown("## 🕵️ Be the Fraudster")
st.caption("Submit a suspicious transaction and watch the AI agent catch you on the big screen.")

with st.form("txn_form", clear_on_submit=True):
    name = st.text_input("Your name (shown on screen)", placeholder="e.g. Alex", max_chars=30)
    amount = st.number_input("Amount (₹)", min_value=1, max_value=999999, value=8400)
    merchant = st.selectbox(
        "Merchant",
        ["Crypto Exchange", "Wire Transfer", "ATM Withdrawal", "Amazon", "Gas Station"],
    )
    card_last4 = st.text_input("Fake card — last 4 digits", placeholder="e.g. 4242", max_chars=4)
    submitted = st.form_submit_button("🚨 Send transaction", type="primary", use_container_width=True)

if submitted:
    if not name.strip():
        st.error("Please enter your name.")
    elif len(card_last4.strip()) != 4 or not card_last4.strip().isdigit():
        st.error("Card last 4 must be exactly 4 digits.")
    else:
        scenario = pick_scenario(merchant, float(amount))
        q.init_db()
        q.enqueue(name.strip(), float(amount), merchant, card_last4.strip(), scenario.id)
        st.success("Transaction sent! Watch the Mission Control screen.")
        st.balloons()
