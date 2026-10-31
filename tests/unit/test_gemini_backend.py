"""agent/gemini_backend.py with a fake client: no network, no SDK, no Pydantic needed."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from agent import gemini_backend as gb  # noqa: E402


class Log:
    def __init__(self):
        self.llm, self.notes = [], []

    def record_llm(self, phase, resp, dt):
        self.llm.append((phase, resp.usage.input_tokens, resp.usage.output_tokens))

    def note(self, msg, **kw):
        self.notes.append((msg, kw))


def resp(text=None, calls=None, prompt=10, out=5):
    parts = []
    if text is not None:
        parts.append(SimpleNamespace(text=text, thought=False, function_call=None))
    for name, args in calls or []:
        parts.append(SimpleNamespace(text=None, thought=False, function_call=SimpleNamespace(name=name, args=args)))
    cand = SimpleNamespace(content=SimpleNamespace(role="model", parts=parts), finish_reason="STOP")
    return SimpleNamespace(candidates=[cand], usage_metadata=SimpleNamespace(prompt_token_count=prompt, candidates_token_count=out,
                                                                           cached_content_token_count=2, thoughts_token_count=1), response_id="r1")


class FakeClient:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self._gen))

    async def _gen(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": list(contents), "config": config})
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class Schema:
    @staticmethod
    def model_json_schema():
        return {"type": "object", "properties": {"verdict": {"type": "string"}}, "required": ["verdict"]}

    @classmethod
    def model_validate_json(cls, raw):
        d = json.loads(raw)
        if "verdict" not in d:
            raise ValueError("verdict missing")
        return SimpleNamespace(**d)


S = SimpleNamespace(gemini_api_key="x", gemini_model="gemini-test", max_tokens=100)


def test_clean_schema_resolves_refs_and_nullables():
    raw = {"$defs": {"Pt": {"type": "object", "properties": {"x": {"type": "integer"}}, "title": "Pt", "additionalProperties": False}},
           "type": "object", "title": "T",
           "properties": {"a": {"$ref": "#/$defs/Pt"}, "b": {"anyOf": [{"type": "string"}, {"type": "null"}], "description": "d"},
                          "c": {"type": ["integer", "null"]}, "d": {"type": "array", "items": {"type": "string"}, "default": []}},
           "required": ["a"]}
    out = gb.clean_schema(raw)
    assert out["properties"]["a"] == {"type": "object", "properties": {"x": {"type": "integer"}}}
    assert out["properties"]["b"] == {"type": "string", "nullable": True, "description": "d"}
    assert out["properties"]["c"] == {"type": "integer", "nullable": True}
    assert out["properties"]["d"] == {"type": "array", "items": {"type": "string"}}
    assert "title" not in out and "$defs" not in out and out["required"] == ["a"]


def test_history_merges_same_role_and_maps_assistant_to_model():
    c = gb.contents_from_history([{"role": "user", "content": "a"}, {"role": "user", "content": "b"}, {"role": "assistant", "content": "c"}])
    assert [x["role"] for x in c] == ["user", "model"] and len(c[0]["parts"]) == 2


def test_model_for_never_sends_a_claude_name_to_gemini():
    b = gb.GeminiBackend(S, client=FakeClient([]))
    assert b.model_for("claude-sonnet-5") == "gemini-test" and b.model_for(None) == "gemini-test"
    assert b.model_for("gemini-x") == "gemini-x"


def test_parse_retries_invalid_json_then_validates():
    client = FakeClient([resp('{"nope": 1}'), resp('{"verdict": "fraud"}')])
    b, log, hist = gb.GeminiBackend(S, client=client), Log(), []
    out = asyncio.run(b.parse(phase="P4", schema=Schema, user_text="decide", history=hist, system=[{"text": "sys"}], tool_defs=[], model="claude-x", log=log))
    assert out.verdict == "fraud" and len(client.calls) == 2 and client.calls[0]["model"] == "gemini-test"
    assert client.calls[0]["config"]["response_mime_type"] == "application/json" and "response_json_schema" in client.calls[0]["config"]
    assert hist[-1]["role"] == "assistant" and log.llm[0] == ("P4", 8, 6)      # prompt 10 - cached 2; out 5 + thoughts 1
    assert any("retrying" in n[0] for n in log.notes)


def test_parse_drops_schema_when_api_rejects_it():
    client = FakeClient([RuntimeError("400 INVALID_ARGUMENT bad schema keyword"), resp('{"verdict": "legitimate"}')])
    b, log = gb.GeminiBackend(S, client=client), Log()
    out = asyncio.run(b.parse(phase="P4", schema=Schema, user_text="x", history=[], system="s", tool_defs=[], model="m", log=log))
    assert out.verdict == "legitimate" and "response_json_schema" not in client.calls[1]["config"] and b._use_schema is False


def test_investigate_runs_tools_and_keeps_a_trace():
    seen = []

    class Tool:
        def to_dict(self):
            return {"name": "card_profile", "description": "d", "input_schema": {"type": "object", "properties": {"limit": {"type": "integer"}}}}

        async def call(self, args):
            seen.append(args)
            return json.dumps({"n": 3})

    client = FakeClient([resp(calls=[("card_profile", {"limit": 5.0}), ("ghost", {})]), resp("done: looks consistent")])
    b, log, hist = gb.GeminiBackend(S, client=client), Log(), []
    asyncio.run(b.investigate(phase="P2", user_text="go", history=hist, system="s", tools=[Tool()], model="claude-x", log=log, max_iterations=4))
    assert seen == [{"limit": 5}] and isinstance(seen[0]["limit"], int)
    sent = client.calls[1]["contents"]
    replies = sent[-1]["parts"]
    assert [r["function_response"]["name"] for r in replies] == ["card_profile", "ghost"]
    assert "not available" in replies[1]["function_response"]["response"]["result"]
    assert client.calls[0]["config"]["automatic_function_calling"] == {"disable": True}
    assert hist[-2]["content"].startswith("TOOL TRACE") and hist[-1]["content"].startswith("done")
    assert any("denied a tool" in n[0] for n in log.notes)


def test_fails_closed_after_bounded_retries(monkeypatch):
    async def no_sleep(_):
        return None

    monkeypatch.setattr(gb.asyncio, "sleep", no_sleep)
    client = FakeClient([RuntimeError("503 unavailable")] * 3)
    b, log = gb.GeminiBackend(S, client=client), Log()
    with pytest.raises(RuntimeError, match="failed after 3 attempts"):
        asyncio.run(b.parse(phase="P5", schema=Schema, user_text="x", history=[], system="s", tool_defs=[], model="m", log=log))
    assert len(client.calls) == 3


def test_empty_candidates_raise_instead_of_inventing_an_answer():
    bad = SimpleNamespace(candidates=[], prompt_feedback="BLOCKED", usage_metadata=None, response_id="")
    client = FakeClient([bad] * 3)
    b = gb.GeminiBackend(S, client=client)
    with pytest.raises(RuntimeError):
        asyncio.run(b.parse(phase="P5", schema=Schema, user_text="x", history=[], system="s", tool_defs=[], model="m", log=Log()))
