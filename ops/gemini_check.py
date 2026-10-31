"""ops/gemini_check.py: does the Gemini key work, and which models can it use?   (stdlib only)

    python -m ops.gemini_check                  # list models that support generateContent
    python -m ops.gemini_check --model NAME     # also make one tiny call with that model

Reads GEMINI_API_KEY (or GOOGLE_API_KEY) from the environment or .env. The key is sent in a header and never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://generativelanguage.googleapis.com/v1beta"


def _key() -> str:
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if os.environ.get(name):
            return os.environ[name].strip()
    env = Path(__file__).resolve().parents[1] / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith(("GEMINI_API_KEY=", "GOOGLE_API_KEY=")):
                v = line.split("=", 1)[1].split(" #")[0].strip().strip("\"'")
                if v:
                    return v
    return ""


def _call(path: str, key: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(f"{BASE}/{path}", data=None if body is None else json.dumps(body).encode(),
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": {"code": e.code, "message": e.read().decode()[:400]}}
    except Exception as e:  # noqa: BLE001
        return {"error": {"code": 0, "message": f"{type(e).__name__}: {e}"}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="")
    a = ap.parse_args()
    key = _key()
    if not key:
        print("FAIL: no GEMINI_API_KEY in the environment or .env")
        return 1
    print(f"key found (length {len(key)}, starts {key[:3]}...)")
    res = _call("models?pageSize=200", key)
    if "error" in res:
        print(f"FAIL listing models: {res['error']}")
        return 1
    names = sorted(m["name"].split("/")[-1] for m in res.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", []))
    print(f"{len(names)} models support generateContent:")
    for n in names:
        print("  ", n)
    if a.model:
        out = _call(f"models/{a.model}:generateContent", key, {"contents": [{"role": "user", "parts": [{"text": "Reply with the single word: ready"}]}]})
        if "error" in out:
            print(f"FAIL calling {a.model}: {out['error']}")
            return 1
        text = "".join(p.get("text", "") for c in out.get("candidates", [])[:1] for p in c.get("content", {}).get("parts", []))
        print(f"{a.model} replied: {text.strip()[:80]!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
