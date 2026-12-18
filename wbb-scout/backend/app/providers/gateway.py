"""Client for an OpenAI-compatible model gateway, written against U-M GPT Toolkit's published examples.

Those examples (github.com/umich-ai-resources/ITS-Examples) construct `OpenAI(api_key=..., base_url=...)` and call
`models.list()` and `chat.completions.create(...)`: a bearer key, a base URL from the user's toolkit key page, and the
standard paths under it. This module speaks that protocol over httpx (already a dependency) and adds what the
assistant needs and the examples do not demonstrate: streaming and function tools. Both are standard Chat Completions
features, but support varies by model on any gateway, so `check()` exists to test a model before it is used.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Self
from urllib.parse import urlparse

import httpx


class GatewayError(RuntimeError):
    """A failure worth showing the user as-is."""


def validate_base_url(url: str) -> str:
    """Normalised base URL. HTTPS only (plain http is allowed for localhost), because the API key is sent to it."""
    u = urlparse(url.strip())
    local = u.hostname in ("localhost", "127.0.0.1", "::1")
    if u.scheme not in ("https", "http") or not u.hostname or (u.scheme == "http" and not local):
        raise GatewayError("The gateway base URL must start with https:// (copy it from your toolkit key page).")
    return url.strip().rstrip("/")


@dataclass
class Turn:
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)  # [{"id", "name", "arguments" (raw JSON string)}]
    finish: str | None = None
    usage: dict = field(default_factory=dict)

    def message(self) -> dict:
        """This turn as an assistant message for the next request."""
        m: dict[str, Any] = {"role": "assistant", "content": self.text or None}
        if self.tool_calls:
            m["tool_calls"] = [{"id": c["id"], "type": "function",
                                "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}} for c in self.tool_calls]
        return m


def _explain(r: httpx.Response) -> str:
    try:
        body = r.json()
        err = body.get("error", body) if isinstance(body, dict) else body
        detail = err.get("message") if isinstance(err, dict) else str(err)
    except ValueError:
        detail = r.text
    detail = (detail or "").strip()[:300]
    if r.status_code in (401, 403):
        return ("The gateway rejected this API key" + (f": {detail}" if detail else ".")
                + " Check the key and base URL on your toolkit key page.")
    if r.status_code == 404:
        return "The gateway has no such model or endpoint" + (f": {detail}" if detail else ". Check the base URL and model.")
    if r.status_code == 429:
        return "The gateway is rate limiting or the budget for this key is used up" + (f": {detail}" if detail else ".")
    return f"Gateway error {r.status_code}" + (f": {detail}" if detail else "")


class Gateway:
    def __init__(self, base_url: str, api_key: str, transport: httpx.BaseTransport | None = None, timeout: float = 300):
        if not api_key:
            raise GatewayError("No gateway API key is configured.")
        self._http = httpx.Client(base_url=validate_base_url(base_url) + "/", transport=transport,
                                  headers={"Authorization": f"Bearer {api_key}"},
                                  timeout=httpx.Timeout(timeout, connect=15))

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self._http.close()

    def _send(self, method: str, path: str, stream: bool = False, **kw) -> httpx.Response:
        try:
            return self._http.send(self._http.build_request(method, path, **kw), stream=stream)
        except httpx.HTTPError as e:
            raise GatewayError(f"Couldn't reach the model gateway ({type(e).__name__}). Check the base URL and network.") from e

    def models(self) -> list[str]:
        r = self._send("GET", "models")
        if r.status_code != 200:
            raise GatewayError(_explain(r))
        try:
            data = r.json()
            rows = data.get("data", data) if isinstance(data, dict) else data
            return sorted({str(m["id"] if isinstance(m, dict) else m) for m in rows})
        except (ValueError, KeyError, TypeError) as e:
            raise GatewayError("The gateway's model list was not in the expected format. Check the base URL.") from e

    def stream(self, model: str, messages: list[dict], tools: list[dict] | None = None,
               allow_tools: bool = True) -> Iterator[tuple[str, Any]]:
        """Yield ("text", str) as the answer arrives, then ("turn", Turn) once.

        `allow_tools=False` keeps the tool list (earlier tool calls in `messages` need it) but forbids a new call."""
        body: dict[str, Any] = {"model": model, "messages": messages, "stream": True,
                                "stream_options": {"include_usage": True}}
        if tools:
            body["tools"] = tools
            if not allow_tools:
                body["tool_choice"] = "none"
        r = self._open(body)
        turn, calls = Turn(), {}
        try:
            for line in r.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                if chunk.get("error"):
                    err = chunk["error"]
                    raise GatewayError(f"Gateway error: {err.get('message', err) if isinstance(err, dict) else err}")
                if chunk.get("usage"):
                    turn.usage = chunk["usage"]
                for choice in chunk.get("choices") or []:
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        turn.text += delta["content"]
                        yield "text", delta["content"]
                    for tc in delta.get("tool_calls") or []:
                        c = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                        fn = tc.get("function") or {}
                        c["id"] = tc.get("id") or c["id"]
                        c["name"] += fn.get("name") or ""
                        c["arguments"] += fn.get("arguments") or ""
                    if choice.get("finish_reason"):
                        turn.finish = choice["finish_reason"]
        except httpx.HTTPError as e:
            raise GatewayError(f"The connection to the model gateway dropped ({type(e).__name__}).") from e
        finally:
            r.close()
        turn.tool_calls = [{**c, "id": c["id"] or f"call_{i}"} for i, c in sorted(calls.items()) if c["name"]]
        yield "turn", turn

    def _open(self, body: dict) -> httpx.Response:
        r = self._send("POST", "chat/completions", json=body, stream=True)
        if r.status_code == 400 and "stream_options" in body:  # some backends reject the usage option: go without it
            r.read()
            r.close()
            r = self._send("POST", "chat/completions", json={k: v for k, v in body.items() if k != "stream_options"}, stream=True)
        if r.status_code != 200:
            r.read()
            msg = _explain(r)
            r.close()
            raise GatewayError(msg)
        return r

    def check(self, model: str) -> dict:
        """Does this model stream and call a function tool through this gateway? One tiny request."""
        tool = {"type": "function", "function": {
            "name": "ping", "description": "Connection test. Call this once with word='ok'.",
            "parameters": {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"]}}}
        turn = None
        for kind, val in self.stream(model, [{"role": "user", "content": "Call the ping tool with word='ok'."}], [tool]):
            if kind == "turn":
                turn = val
        called = bool(turn and any(c["name"] == "ping" for c in turn.tool_calls))
        return {"model": model, "streaming": True, "tool_calling": called}
