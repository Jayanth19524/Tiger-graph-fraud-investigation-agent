"""demo/injector.py — FastAPI server for the audience submission form.

Routes:
  GET /        — mobile-optimised "be the fraudster" HTML form
  POST /submit — receives form, maps to scenario, enqueues, returns success page
  GET /qr      — PNG QR code pointing to this server's submission URL
"""
from __future__ import annotations
import io
import socket

import qrcode
from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse, StreamingResponse

from demo.scenarios import pick_scenario
from demo import queue as q

app = FastAPI()

_FORM_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Be the Fraudster</title>
  <style>
    *{box-sizing:border-box}
    body{font-family:system-ui,sans-serif;background:#0d1117;color:#c9d1d9;
         max-width:440px;margin:0 auto;padding:28px 16px}
    h1{color:#f85149;font-size:1.5rem;margin:0 0 4px}
    .sub{color:#8b949e;font-size:.9rem;margin:0 0 24px}
    label{display:block;font-size:.8rem;color:#8b949e;margin-bottom:4px;margin-top:12px}
    input,select{width:100%;padding:10px 12px;border-radius:6px;
                  border:1px solid #30363d;background:#161b22;color:#c9d1d9;
                  font-size:1rem}
    button{width:100%;margin-top:20px;padding:13px;background:#f85149;color:#fff;
            border:none;border-radius:6px;font-size:1.05rem;font-weight:700;cursor:pointer}
    button:active{background:#da3633}
  </style>
</head>
<body>
  <h1>🕵️ Be the Fraudster</h1>
  <p class="sub">Submit a suspicious transaction and watch the AI agent catch you on the big screen.</p>
  <form method="POST" action="/submit">
    <label>Your name (shown on screen)</label>
    <input type="text" name="name" placeholder="e.g. Alex" required maxlength="30">
    <label>Amount (₹)</label>
    <input type="number" name="amount" placeholder="e.g. 8400" min="1" max="99999" required>
    <label>Merchant</label>
    <select name="merchant">
      <option value="Crypto Exchange">Crypto Exchange 🪙</option>
      <option value="Wire Transfer">Wire Transfer 🏦</option>
      <option value="ATM Withdrawal">ATM Withdrawal 💵</option>
      <option value="Amazon">Amazon 📦</option>
      <option value="Gas Station">Gas Station ⛽</option>
    </select>
    <label>Fake card — last 4 digits</label>
    <input type="text" name="card_last4" placeholder="e.g. 4242"
           maxlength="4" pattern="[0-9]{4}" inputmode="numeric" required>
    <button type="submit">🚨 Send transaction</button>
  </form>
</body>
</html>"""

_SUCCESS_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Transaction sent!</title>
  <style>
    body{font-family:system-ui,sans-serif;background:#0d1117;color:#c9d1d9;
         text-align:center;padding:60px 16px}
    .icon{font-size:3.5rem;margin-bottom:12px}
    h1{color:#3fb950}
    p{color:#8b949e}
  </style>
</head>
<body>
  <div class="icon">✅</div>
  <h1>Transaction sent!</h1>
  <p>Watch the big screen — the agent is on the case.</p>
</body>
</html>"""


@app.on_event("startup")
def startup():
    q.init_db()


@app.get("/", response_class=HTMLResponse)
def form():
    return _FORM_HTML


@app.post("/submit", response_class=HTMLResponse)
def submit(
    name: str = Form(...),
    amount: float = Form(...),
    merchant: str = Form(...),
    card_last4: str = Form(...),
):
    scenario = pick_scenario(merchant, amount)
    q.enqueue(name.strip(), amount, merchant, card_last4.strip(), scenario.id)
    return _SUCCESS_HTML


@app.get("/qr")
def qr_image():
    """Return a PNG QR code for the submission form URL (auto-detects local IP)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        ip = "localhost"
    url = f"http://{ip}:8502"
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/png")
