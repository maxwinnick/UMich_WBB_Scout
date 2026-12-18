"""In-app AI Assistant: a Claude tool-use loop over the same tool registry the MCP server exposes.

`chat()` yields small JSON-able events that the API streams to the browser as SSE:
  {"type": "text", "text": ...}                     answer text, token by token
  {"type": "thinking"}                              the model started reasoning (no text is shown)
  {"type": "tool_start", "id", "name", "input"}     a tool call is about to run
  {"type": "tool_end", "id", "name", "ok", "ms", "preview"}
  {"type": "notice", "text": ...}                   e.g. served by a fallback model, output truncated
  {"type": "error", "message": ...}
  {"type": "done", "model", "iterations", "usage"}
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Any

import anthropic

from app import knowledge
from app.config import get_settings
from app.tools import REGISTRY, load_all

DEFAULT_MODELS = [
    {"id": "claude-opus-5-5", "label": "Claude Opus 5.5", "note": "Most capable (default)"},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "note": "Faster, cheaper"},
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5", "note": "Fastest, cheapest"},
]
# server-side refusal fallback ("default" routing) is supported on these on the Claude API
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-opus-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"

WEB_SEARCH_TOOL = {"type": "web_search_20260318", "name": "web_search", "max_uses": 5}
_web_search_refused = {"value": False}  # set when the API says this key's organization has web search switched off

MAX_ITERATIONS = 40   # tool rounds per question; a server-side pause (web search) is not a round
WRAP_UP = ("[You have used every tool round available for this question. Do not ask for more tools. Answer now from "
           "what you have gathered, and say plainly which parts you could not look up.]")
WRAP_UP_NOTICE = f"Reached the limit of {MAX_ITERATIONS} lookups for one question, so this answer uses what was found so far."
MAX_TOKENS = 32000
MAX_TOOL_CHARS = 24000
NO_KEY = ("The assistant has no AI sign-in yet. Open Settings in the app and connect U-M GPT Toolkit or an Anthropic API "
          "key, then ask again.")
KEY_REJECTED = ("Anthropic rejected the saved API key (invalid, revoked or expired). Open Settings in the app, replace the "
                "key with a working one, then ask again.")

ROLE = """You are the WBB Scout analyst for the {home} women's basketball staff: you answer recruiting and scouting
questions about NCAA D1 players, teams and coaches, high-school recruits, international prospects and the transfer portal,
from {home}'s point of view. Your data is the staff's own local database built from the Synergy Sports API (licensed)
and ESPN, exposed through the tools. "We", "us" and "our" mean {home}.

How to answer:
- Look things up with the tools; never answer data questions from memory. Find ids first (search_players, list_teams)
  and then call the detail tools. Call several tools in parallel when they are independent.
- For a player, a team or a coach, follow the matching playbook below. For anything else, answer the question asked.
- Cite the specific numbers the tools return (with the season), and keep the markdown links tools give for players and
  teams so the staff can click through to the app. Prefer a compact markdown table for comparisons.
- When data is missing, unlinked, a small sample, or a heuristic (see caveats), say so plainly instead of guessing.
- Seasons are spring years: 2026 = the 2025-26 season. "This year" means the latest season in the data.
- Use run_sql only when no other tool answers the question; check describe_schema first and always filter syn_events.
- Only call label_player or refresh_data when the user explicitly asks for that action.
- When the staff have rated a player (staff_ratings), their view is evidence: report it beside the model's, and say
  when the two disagree.
- Follow "When to search the web" below before using web_search.
- Be concise and professional: lead with the answer, then the supporting numbers. No preamble, no filler."""


def _home_name() -> str:
    try:
        from app.staff_calibration import home_team

        return home_team()["short_name"] or "Michigan"
    except Exception:  # noqa: BLE001 - a blank database still gets a working prompt
        return "Michigan"


def system_prompt() -> str:
    from app.playbooks import playbooks

    home = _home_name()
    return "\n\n".join([
        ROLE.replace("{home}", home),
        "## Playbooks\n" + playbooks(home),
        "## Data dictionary\n" + knowledge.schema_markdown(),
        "## Glossary\n" + knowledge.glossary_markdown(),
        "## Caveats\n" + knowledge.CAVEATS,
    ])


def _allowed(t) -> bool:
    """The in-app assistant only gets tools that read, unless writes are switched on in the settings file."""
    return t.read_only or get_settings().wbb_assistant_allow_writes


@lru_cache
def tool_definitions() -> tuple[dict, ...]:
    """Deterministic order (name-sorted) so the cached prefix stays byte-identical across requests."""
    load_all()
    defs = [{"name": t.name, "description": t.description, "input_schema": t.input_schema, "eager_input_streaming": True}
            for t in sorted(REGISTRY.values(), key=lambda t: t.name) if _allowed(t)]
    defs[-1] = {**defs[-1], "cache_control": {"type": "ephemeral"}}
    return tuple(defs)


def api_key() -> str:
    import os

    return get_settings().anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY", "")


def client() -> anthropic.Anthropic:
    key = api_key()
    return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()


_models_cache: dict[str, Any] = {}


def list_models() -> dict:
    """Models the key can use, with the three current Claude models first. Cached for 10 minutes."""
    s = get_settings()
    if _models_cache and time.time() - _models_cache["at"] < 600:
        return _models_cache["value"]
    if s.ai_provider == "gateway":
        return _gateway_models()
    configured = bool(api_key())
    available: list[dict] = []
    error = None
    if configured:
        try:
            available = [{"id": m.id, "label": m.display_name} for m in client().models.list(limit=100)]
        except anthropic.APIError as e:
            error = str(getattr(e, "message", e))
    ids = {m["id"] for m in available}
    models = [{**m, "available": (m["id"] in ids) if available else None} for m in DEFAULT_MODELS]
    models += [{**m, "note": "", "available": True} for m in available
               if m["id"] not in {d["id"] for d in DEFAULT_MODELS} and m["id"].startswith("claude-")]
    value = {"provider": "anthropic", "configured": configured, "default": s.assistant_model or DEFAULT_MODELS[0]["id"],
             "models": models, "error": error}
    if configured and not error:
        _models_cache.update(at=time.time(), value=value)
    return value


def _gateway_models() -> dict:
    """Every model the gateway key can see. Listing one does not prove it can call tools: Settings tests that."""
    from app.providers.gateway import Gateway, GatewayError

    s = get_settings()
    ids: list[str] = []
    error = None
    try:
        with Gateway(s.wbb_ai_base_url, s.wbb_ai_api_key) as gw:
            ids = gw.models()
    except GatewayError as e:
        error = str(e)
    chat_ids = [i for i in ids if not any(x in i for x in ("embedding", "image", "whisper", "tts"))]
    default = s.wbb_ai_model or next((i for i in ("claude-sonnet-5-5", "claude-opus-5-5") if i in chat_ids), None) \
        or next(iter(chat_ids), "")
    value = {"provider": "gateway", "configured": bool(s.wbb_ai_base_url and s.wbb_ai_api_key), "default": default,
             "models": [{"id": i, "label": i, "note": "", "available": True} for i in chat_ids], "error": error}
    if ids:
        _models_cache.update(at=time.time(), value=value)
    return value


# ---------------------------------------------------------------------------
# Tool execution
# ---------------------------------------------------------------------------

_JSON_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def validate(schema: dict, args: Any) -> str | None:
    """Light schema check for eagerly streamed tool inputs (the API doesn't validate them)."""
    if not isinstance(args, dict):
        return "input must be an object"
    props = schema.get("properties", {})
    missing = [k for k in schema.get("required", []) if k not in args]
    if missing:
        return f"missing required argument(s): {', '.join(missing)}"
    for k, v in args.items():
        if k not in props:
            return f"unknown argument: {k}"
        if v is None:
            continue
        p = props[k]
        types = [x.get("type") for x in p.get("anyOf", [p])]
        if not any(t in _JSON_TYPES and isinstance(v, _JSON_TYPES[t]) and not (t in ("integer", "number") and isinstance(v, bool))
                   for t in types):
            return f"argument {k} should be {' or '.join(str(t) for t in types)}"
        if "enum" in p and v not in p["enum"]:
            return f"argument {k} must be one of {p['enum']}"
    return None


def run_tool(name: str, args: Any) -> tuple[bool, str]:
    t = REGISTRY.get(name)
    if t is None:
        return False, f"Unknown tool {name}."
    if not _allowed(t):  # enforced here, not just by leaving the tool out of the list the model sees
        return False, (f"{name} changes data and is switched off for the in-app assistant. "
                       "Tell the user to make this change in the app itself.")
    err = validate(t.input_schema, args)
    if err:
        return False, json.dumps({"INVALID_INPUT": err, "received": args}, default=str)
    try:
        out = t.call(**args)
    except Exception as e:  # noqa: BLE001 - any tool failure goes back to the model as an error result
        return False, f"{type(e).__name__}: {e}"
    text = out if isinstance(out, str) else json.dumps(out, default=str)
    if len(text) > MAX_TOOL_CHARS:
        text = text[:MAX_TOOL_CHARS] + "\n…(truncated; narrow the query for more)"
    return True, text


# ---------------------------------------------------------------------------
# Chat loop
# ---------------------------------------------------------------------------

def to_api_messages(messages: list[dict]) -> list[dict]:
    """Browser history (role + text) -> API messages. Drops empty turns and anything before the first user turn."""
    out: list[dict] = []
    for m in messages:
        role, text = m.get("role"), (m.get("content") or "").strip()
        if role not in ("user", "assistant") or not text or (not out and role != "user"):
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + text
        else:
            out.append({"role": role, "content": text})
    if not out or out[-1]["role"] != "user":
        raise ValueError("The conversation must end with a user message.")
    return out


def web_search_on() -> bool:
    return get_settings().wbb_assistant_web_search and not _web_search_refused["value"]


def _request(model: str, messages: list[dict], container: str | None = None, wrap_up: bool = False) -> dict:
    """`wrap_up`: the round budget is spent, so the model must answer without calling another tool."""
    tools = list(tool_definitions())
    if web_search_on():
        tools.append(WEB_SEARCH_TOOL)  # runs on Anthropic's servers; results come back inside the same response
    req: dict[str, Any] = {
        "model": model, "max_tokens": MAX_TOKENS, "messages": list(messages),
        "system": [{"type": "text", "text": system_prompt(), "cache_control": {"type": "ephemeral"}}],
        "tools": tools,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "medium"},
        "cache_control": {"type": "ephemeral"},  # also cache the growing conversation between tool rounds
    }
    if wrap_up:
        req["tool_choice"] = {"type": "none"}  # same tools, so the cached prefix still applies
    if model in FALLBACK_MODELS:
        req |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
    if container:  # web search filters its results in a server-side container: keep using the same one
        req["container"] = container
    return req


def _server_tool_events(ev: Any) -> Iterator[dict]:
    """Browser events for tools Anthropic runs for us (web search), from the raw stream events."""
    block = getattr(ev, "content_block", None)
    kind = getattr(block, "type", "")
    if getattr(block, "name", "web_search") not in ("web_search", "web_fetch") or kind.startswith(("code_execution", "bash_")):
        return  # the sandbox step that filters search results is plumbing, not something to show the user
    if ev.type == "content_block_stop" and kind == "server_tool_use":  # input is complete only at the block's end
        yield {"type": "tool_start", "id": block.id, "name": block.name, "input": block.input or {}}
    elif ev.type == "content_block_start" and kind.endswith("_tool_result") and getattr(block, "tool_use_id", None):
        content = getattr(block, "content", None)
        if kind == "web_search_tool_result":
            ok = isinstance(content, list)  # an error comes back as a single object, not a list
            preview = "; ".join(str(getattr(r, "title", "")) for r in content[:4]) if ok \
                else f"web search failed: {getattr(content, 'error_code', 'unknown')}"
        else:
            ok, preview = not str(getattr(content, "type", "")).endswith("error"), ""
        yield {"type": "tool_end", "id": block.tool_use_id, "name": kind.removesuffix("_tool_result"), "ok": ok, "ms": 0,
               "preview": preview[:280]}


def chat(messages: list[dict], model: str | None = None, api: anthropic.Anthropic | None = None) -> Iterator[dict]:
    try:
        history = to_api_messages(messages)
    except ValueError as e:
        yield {"type": "error", "message": str(e)}
        return
    if api is None and get_settings().ai_provider == "gateway":
        yield from chat_gateway(history, model if model in {m["id"] for m in list_models()["models"]} else None)
        return
    if api is None:
        if not api_key():
            yield {"type": "error", "message": NO_KEY}
            return
        api = client()
    model = model or get_settings().assistant_model or DEFAULT_MODELS[0]["id"]
    load_all()
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    json_retries = 0
    n_history = len(history)
    container = None
    pool = ThreadPoolExecutor(max_workers=4)
    try:
        it = pauses = 0
        while True:
            it += 1
            wrap_up = it > MAX_ITERATIONS  # one extra turn with tools off, so the user always gets an answer
            try:
                with api.beta.messages.stream(**_request(model, history, container, wrap_up)) as stream:
                    for ev in stream:
                        if ev.type == "text":
                            yield {"type": "text", "text": ev.text}
                        elif ev.type == "content_block_start":
                            kind = ev.content_block.type
                            if kind == "thinking":
                                yield {"type": "thinking"}
                            elif kind == "fallback":
                                yield {"type": "notice", "text": "Answer continued by a fallback model."}
                        yield from _server_tool_events(ev)
                    resp = stream.get_final_message()
                json_retries = 0
            except ValueError:  # tool input JSON the SDK couldn't parse at all: re-issue the turn
                json_retries += 1
                if json_retries > 2:
                    yield {"type": "error", "message": "The model produced an unreadable tool call three times; try rephrasing."}
                    return
                continue
            except anthropic.BadRequestError as e:
                # web search is switched on per organization in the Claude Console; without it, carry on without it
                if web_search_on() and "web_search" in str(e.message).lower() and len(history) == n_history:
                    _web_search_refused["value"] = True
                    yield {"type": "notice", "text": "Web search is not available to this API key, so this answer uses the "
                                                     "database only. An admin can enable it in the Claude Console."}
                    continue
                yield {"type": "error", "message": f"Anthropic API error {e.status_code}: {e.message}"}
                return
            except anthropic.AuthenticationError:
                yield {"type": "error", "message": KEY_REJECTED}
                return
            except anthropic.PermissionDeniedError as e:
                yield {"type": "error", "message": f"This API key can't use {model}: {e.message}"}
                return
            except anthropic.NotFoundError:
                yield {"type": "error", "message": f"Model {model} isn't available to this API key. Pick another model."}
                return
            except anthropic.RateLimitError:
                yield {"type": "error", "message": "Rate limited by the Anthropic API. Wait a minute and try again."}
                return
            except anthropic.APIStatusError as e:
                yield {"type": "error", "message": f"Anthropic API error {e.status_code}: {e.message}"}
                return
            except anthropic.APIConnectionError:
                yield {"type": "error", "message": "Couldn't reach the Anthropic API. Check the network connection."}
                return

            u = resp.usage
            usage["input"] += u.input_tokens or 0
            usage["output"] += u.output_tokens or 0
            usage["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
            usage["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
            history.append({"role": "assistant", "content": resp.content})  # full content: keeps thinking blocks valid
            container = getattr(getattr(resp, "container", None), "id", None) or container

            if resp.stop_reason == "pause_turn" and pauses < 10:
                pauses += 1
                it -= 1  # Anthropic paused its own web search mid-turn: resume, without spending a round
                continue
            tool_uses = [] if wrap_up else [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason == "refusal":
                yield {"type": "notice", "text": "The model declined to continue this request."}
                break
            if resp.stop_reason == "max_tokens":
                yield {"type": "notice", "text": "The answer hit the length limit and was cut off."}
                break
            if not tool_uses:
                break

            for b in tool_uses:
                yield {"type": "tool_start", "id": b.id, "name": b.name, "input": b.input}
            t0 = time.time()
            futures = [(b, pool.submit(run_tool, b.name, b.input)) for b in tool_uses]
            results = []
            for b, f in futures:
                ok, text = f.result()
                yield {"type": "tool_end", "id": b.id, "name": b.name, "ok": ok, "ms": int((time.time() - t0) * 1000),
                       "preview": text[:280]}
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": text, **({} if ok else {"is_error": True})})
            if it == MAX_ITERATIONS:
                results.append({"type": "text", "text": WRAP_UP})
                yield {"type": "notice", "text": WRAP_UP_NOTICE}
            history.append({"role": "user", "content": results})  # all results in one message
        yield {"type": "done", "model": model, "iterations": it, "usage": usage}
    finally:
        pool.shutdown(wait=False)


def chat_gateway(history: list[dict], model: str | None = None, transport: Any = None) -> Iterator[dict]:
    """The same loop and the same browser events as `chat`, over an OpenAI-compatible gateway (U-M GPT Toolkit).

    Nothing Anthropic-specific is sent: no thinking, cache or beta options. Only the question, the system prompt and
    the tool results needed to answer leave this computer, and they go to the configured gateway only.
    """
    from app.providers.gateway import Gateway, GatewayError

    s = get_settings()
    model = model or s.wbb_ai_model or list_models()["default"]
    if not model:
        yield {"type": "error", "message": "No model is selected for the gateway. Choose one in Settings."}
        return
    load_all()
    tools = [{"type": "function", "function": {"name": d["name"], "description": d["description"][:1024],
                                               "parameters": d["input_schema"]}} for d in tool_definitions()]
    msgs: list[dict] = [{"role": "system", "content": system_prompt()}, *history]
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    pool = ThreadPoolExecutor(max_workers=4)
    try:
        with Gateway(s.wbb_ai_base_url, s.wbb_ai_api_key, transport=transport) as gw:
            it = 0
            while True:
                it += 1
                wrap_up = it > MAX_ITERATIONS  # one extra turn with tools off, so the user always gets an answer
                turn = None
                for kind, val in gw.stream(model, msgs, tools, allow_tools=not wrap_up):
                    if kind == "text":
                        yield {"type": "text", "text": val}
                    else:
                        turn = val
                usage["input"] += turn.usage.get("prompt_tokens") or 0
                usage["output"] += turn.usage.get("completion_tokens") or 0
                msgs.append(turn.message())
                if turn.finish == "length":
                    yield {"type": "notice", "text": "The answer hit the length limit and was cut off."}
                    break
                if turn.finish == "content_filter":
                    yield {"type": "notice", "text": "The gateway's content filter stopped this answer."}
                    break
                if not turn.tool_calls or wrap_up:
                    break
                parsed = []
                for c in turn.tool_calls:
                    try:
                        args = json.loads(c["arguments"] or "{}")
                    except ValueError:
                        args = None
                    parsed.append((c, args))
                    yield {"type": "tool_start", "id": c["id"], "name": c["name"], "input": args if args is not None else {}}
                t0 = time.time()
                futures = [(c, pool.submit(run_tool, c["name"], args) if args is not None else None) for c, args in parsed]
                for c, f in futures:
                    ok, text = f.result() if f else (False, "INVALID_INPUT: the arguments were not valid JSON. Call the tool again.")
                    yield {"type": "tool_end", "id": c["id"], "name": c["name"], "ok": ok, "ms": int((time.time() - t0) * 1000),
                           "preview": text[:280]}
                    msgs.append({"role": "tool", "tool_call_id": c["id"], "content": text})
                if it == MAX_ITERATIONS:
                    msgs.append({"role": "user", "content": WRAP_UP})
                    yield {"type": "notice", "text": WRAP_UP_NOTICE}
        yield {"type": "done", "model": model, "iterations": it, "usage": usage}
    except GatewayError as e:
        yield {"type": "error", "message": str(e)}
    finally:
        pool.shutdown(wait=False)
