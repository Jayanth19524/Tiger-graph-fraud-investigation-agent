"""Gemini backend for the LLM seam (`LLM_BACKEND=gemini`).

Same two methods as the other backends (agent/llm.py):

    parse(phase, schema, user_text, ...)  -> validated Pydantic object   (structured phases)
    investigate(user_text, tools, ...)    -> manual function-calling loop over the typed read tools (P2)

Design notes
  * Everything is passed to the SDK as plain dicts (contents, config, tools), so the module imports
    nothing from `google.genai` at import time and works across SDK versions.
  * Structured output: the JSON Schema is put in the prompt AND, when the API accepts it, in
    `response_json_schema`. If the API rejects the schema, the backend falls back to prompt-only for
    the rest of the run. The reply is always validated with Pydantic and retried up to 3 times.
  * Tool use: the same typed tool objects the other backends run (`t.to_dict()`, `await t.call(args)`),
    so budgets, clamping, fact recording and `RunLog.record_tool` are identical.
  * Fail closed: a call that keeps failing raises RuntimeError. Nothing is invented and nothing falls
    back to another model or to other data.
  * The model only investigates and explains. Verdict, probability, exposure and approval routes are
    computed by `engine/` from graph facts.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from types import SimpleNamespace
from typing import Any

PARSE_ATTEMPTS = 3
CALL_ATTEMPTS = 3
TOOL_DIGEST_CHARS = 1500

_KEEP = {"type", "description", "properties", "items", "enum", "required", "format", "nullable",
         "minimum", "maximum", "minItems", "maxItems"}


def clean_schema(node: Any, defs: dict | None = None) -> Any:
    """JSON Schema -> the subset Gemini function declarations accept ($ref resolved, anyOf-with-null -> nullable)."""
    defs = defs if defs is not None else (node.get("$defs") or node.get("definitions") or {}) if isinstance(node, dict) else {}
    if isinstance(node, list):
        return [clean_schema(x, defs) for x in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        name = str(node["$ref"]).split("/")[-1]
        return clean_schema(defs.get(name, {}), defs)
    for key in ("anyOf", "oneOf"):
        if key in node:
            options = [o for o in node[key] if not (isinstance(o, dict) and o.get("type") == "null")]
            out = clean_schema(options[0], defs) if options else {"type": "string"}
            if len(options) != len(node[key]) and isinstance(out, dict):
                out["nullable"] = True
            if node.get("description") and isinstance(out, dict):
                out.setdefault("description", node["description"])
            return out
    out: dict[str, Any] = {}
    for k, v in node.items():
        if k not in _KEEP:
            continue
        if k == "type" and isinstance(v, list):
            non_null = [t for t in v if t != "null"]
            out["type"] = non_null[0] if non_null else "string"
            if len(non_null) != len(v):
                out["nullable"] = True
        elif k == "properties":
            out[k] = {name: clean_schema(sub, defs) for name, sub in v.items()}
        elif k == "items":
            out[k] = clean_schema(v, defs)
        else:
            out[k] = v
    if out.get("type") == "object" and "properties" not in out:
        out["properties"] = {}
    return out


def coerce_ints(v: Any) -> Any:
    """JSON numbers arrive as floats; hand whole numbers to the tools as ints."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: coerce_ints(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [coerce_ints(x) for x in v]
    return v


def system_text(system: list[dict] | str) -> str:
    if isinstance(system, str):
        return system
    return "\n\n".join(b.get("text", "") for b in system)


def contents_from_history(history: list[dict]) -> list[dict]:
    """Chat history -> Gemini contents. Consecutive same-role turns are merged into one content."""
    out: list[dict] = []
    for m in history:
        role = "model" if m.get("role") == "assistant" else "user"
        c = m.get("content")
        text = c if isinstance(c, str) else json.dumps(c, default=str)
        if out and out[-1]["role"] == role:
            out[-1]["parts"].append({"text": text})
        else:
            out.append({"role": role, "parts": [{"text": text}]})
    return out


def _parts(resp: Any) -> list[Any]:
    cands = getattr(resp, "candidates", None) or []
    if not cands:
        fb = getattr(resp, "prompt_feedback", None)
        raise RuntimeError(f"Gemini returned no candidates (prompt_feedback={fb})")
    content = getattr(cands[0], "content", None)
    return list(getattr(content, "parts", None) or [])


def response_text(resp: Any) -> str:
    return "".join(p.text for p in _parts(resp) if getattr(p, "text", None) and not getattr(p, "thought", False)).strip()


def usage_shim(resp: Any, model: str) -> Any:
    """What `RunLog.record_llm` reads. Cached input tokens are reported as cache reads."""
    um = getattr(resp, "usage_metadata", None)
    prompt = int(getattr(um, "prompt_token_count", 0) or 0)
    cached = int(getattr(um, "cached_content_token_count", 0) or 0)
    out = int(getattr(um, "candidates_token_count", 0) or 0) + int(getattr(um, "thoughts_token_count", 0) or 0)
    cands = getattr(resp, "candidates", None) or []
    finish = str(getattr(cands[0], "finish_reason", "") or "") if cands else ""
    return SimpleNamespace(
        usage=SimpleNamespace(input_tokens=max(prompt - cached, 0), output_tokens=out,
                              cache_read_input_tokens=cached, cache_creation_input_tokens=0),
        model=model, id=str(getattr(resp, "response_id", "") or ""), stop_reason=finish,
    )


class GeminiBackend:
    name = "gemini"

    def __init__(self, settings: Any, client: Any = None) -> None:
        self.s = settings
        self._client = client
        self._use_schema = True

    def new_case(self) -> None:
        return None

    # -- plumbing -----------------------------------------------------------
    @property
    def client(self) -> Any:
        if self._client is None:
            key = getattr(self.s, "gemini_api_key", "") or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
            if not key:
                raise RuntimeError("LLM_BACKEND=gemini needs GEMINI_API_KEY in .env (or GOOGLE_API_KEY)")
            from google import genai  # lazy: only this backend needs the SDK

            self._client = genai.Client(api_key=key)
        return self._client

    def model_for(self, model: str | None) -> str:
        configured = getattr(self.s, "gemini_model", "") or os.getenv("GEMINI_MODEL") or "gemini-2.5-pro"
        if not model or str(model).lower().startswith("claude"):
            return configured
        return model

    def _config(self, system: list[dict] | str, **extra: Any) -> dict:
        cfg: dict[str, Any] = {"system_instruction": system_text(system),
                               "max_output_tokens": int(getattr(self.s, "max_tokens", 16000) or 16000)}
        temp = os.getenv("GEMINI_TEMPERATURE", "")
        if temp:
            cfg["temperature"] = float(temp)
        cfg.update(extra)
        return cfg

    async def _generate(self, *, model: str, contents: list, config: dict, phase: str, log: Any) -> Any:
        last = ""
        for attempt in range(CALL_ATTEMPTS):
            t0 = time.time()
            try:
                resp = await self.client.aio.models.generate_content(model=model, contents=contents, config=config)
            except Exception as e:  # noqa: BLE001 - SDK raises many types; we classify by message
                last = f"{type(e).__name__}: {str(e)[:300]}"
                if self._use_schema and "response_json_schema" in config and ("schema" in last.lower() or "INVALID_ARGUMENT" in last):
                    self._use_schema = False
                    config = {k: v for k, v in config.items() if k != "response_json_schema"}
                    log.note(f"{phase}: Gemini rejected the response schema; continuing with prompt-only JSON", error=last)
                    continue
                log.note(f"{phase}: Gemini call failed (attempt {attempt + 1}/{CALL_ATTEMPTS})", error=last)
                await asyncio.sleep(2 ** (attempt + 1))
                continue
            log.record_llm(phase, usage_shim(resp, model), time.time() - t0)
            return resp
        raise RuntimeError(f"{phase}: Gemini call failed after {CALL_ATTEMPTS} attempts: {last}")

    # -- interface ----------------------------------------------------------
    async def parse(self, *, phase: str, schema: type, user_text: str, history: list[dict],
                    system: list[dict], tool_defs: list[dict], model: str, log: Any) -> Any:
        model = self.model_for(model)
        js = schema.model_json_schema()
        ask = (f"{user_text}\n\nReply with ONLY one JSON object that validates against this JSON Schema "
               f"(no prose, no markdown fences):\n{json.dumps(js)}")
        history.append({"role": "user", "content": user_text})
        last_err = ""
        for _attempt in range(PARSE_ATTEMPTS):
            contents = contents_from_history(history[:-1]) + [{"role": "user", "parts": [{"text": ask}]}]
            extra: dict[str, Any] = {"response_mime_type": "application/json"}
            if self._use_schema:
                extra["response_json_schema"] = js
            resp = await self._generate(model=model, contents=contents, config=self._config(system, **extra), phase=phase, log=log)
            raw = response_text(resp)
            if raw.startswith("```"):
                raw = raw.strip("`")
                raw = raw[raw.find("{"):] if "{" in raw else raw
            try:
                parsed = schema.model_validate_json(raw)
            except Exception as e:  # noqa: BLE001
                last_err = f"reply did not validate: {str(e)[:300]}"
                log.note(f"{phase}: retrying structured output", error=last_err)
                ask = f"{user_text}\n\nYour previous reply could not be used ({last_err}). Reply again with ONLY the JSON object for this schema:\n{json.dumps(js)}"
                continue
            history.append({"role": "assistant", "content": raw})
            return parsed
        raise RuntimeError(f"{phase}: structured output failed after {PARSE_ATTEMPTS} attempts: {last_err}")

    async def investigate(self, *, phase: str, user_text: str, history: list[dict], system: list[dict],
                          tools: list[Any], model: str, log: Any, max_iterations: int) -> None:
        model = self.model_for(model)
        history.append({"role": "user", "content": user_text})
        by_name = {t.to_dict()["name"]: t for t in tools}
        decls = []
        for t in tools:
            spec = t.to_dict()
            decls.append({"name": spec["name"], "description": spec.get("description", ""),
                          "parameters": clean_schema(spec["input_schema"])})
        config = self._config(system, tools=[{"function_declarations": decls}],
                              automatic_function_calling={"disable": True})
        contents = contents_from_history(history)
        trace: list[str] = []
        final_text = ""
        for _i in range(max(1, max_iterations)):
            resp = await self._generate(model=model, contents=contents, config=config, phase=phase, log=log)
            parts = _parts(resp)
            calls = [p.function_call for p in parts if getattr(p, "function_call", None)]
            if not calls:
                final_text = response_text(resp)
                break
            contents.append(resp.candidates[0].content)          # keep the model turn verbatim (thought signatures)
            replies = []
            for fc in calls:
                name = fc.name
                args = coerce_ints(dict(fc.args or {}))
                t = by_name.get(name)
                if t is None:
                    out = json.dumps({"error": f"{name} is not available in this harness."})
                    log.note("gemini backend denied a tool the agent asked for", tool=name)
                else:
                    try:
                        out = await t.call(dict(args))
                    except Exception as e:  # noqa: BLE001 - one bad call must not kill the loop
                        out = json.dumps({"error": f"{name} failed: {str(e)[:400]}"})
                text = out if isinstance(out, str) else json.dumps(out, default=str)
                trace.append(f"{name}({json.dumps(args, default=str)[:300]}) -> {text[:TOOL_DIGEST_CHARS]}")
                replies.append({"function_response": {"name": name, "response": {"result": text}}})
            contents.append({"role": "user", "parts": replies})
        if trace:
            history.append({"role": "assistant", "content": "TOOL TRACE (truncated):\n" + "\n".join(trace)})
        if final_text:
            history.append({"role": "assistant", "content": final_text})
