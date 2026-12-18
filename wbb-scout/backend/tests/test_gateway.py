"""The U-M GPT Toolkit path: an OpenAI-compatible gateway behind a mocked HTTP transport (no key, no network)."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import assistant, local_settings
from app.config import get_settings
from app.providers.gateway import Gateway, GatewayError, validate_base_url
from app.tools import REGISTRY, tool

BASE = "https://gateway.example.edu/v1"


@tool(name="_gw_echo", read_only=True)
def _gw_echo(word: str) -> str:
    """Echo a word (test tool).

    Args:
        word: Word to echo.
    """
    return f"echo:{word}"


@tool(name="_gw_write", read_only=False)
def _gw_write(word: str) -> str:
    """Pretend to change data (test tool).

    Args:
        word: Anything.
    """
    return "written"


def sse(*chunks, usage=None):
    lines = [f"data: {json.dumps(c)}\n\n" for c in chunks]
    if usage:
        lines.append(f"data: {json.dumps({'choices': [], 'usage': usage})}\n\n")
    return httpx.Response(200, content="".join(lines) + "data: [DONE]\n\n", headers={"content-type": "text/event-stream"})


def delta(finish=None, **d):
    return {"choices": [{"index": 0, "delta": d, "finish_reason": finish}]}


def tool_call(i, name=None, args="", id=None):
    return {"index": i, **({"id": id} if id else {}), "function": {**({"name": name} if name else {}), "arguments": args}}


class Script:
    """Answers each chat request with the next scripted response and records what was sent."""

    def __init__(self, *responses, models=("claude-sonnet-5-5", "gpt-6-luna", "text-embedding-3-small")):
        self.responses, self.requests, self.models = list(responses), [], models

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer k-test"
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": m} for m in self.models]})
        assert request.url.path == "/v1/chat/completions"
        self.requests.append(json.loads(request.content))
        r = self.responses.pop(0)
        return r(self.requests[-1]) if callable(r) else r


@pytest.fixture
def gw_settings(monkeypatch):
    s = get_settings()
    for k, v in {"wbb_ai_provider": "gateway", "wbb_ai_base_url": BASE, "wbb_ai_api_key": "k-test",
                 "wbb_ai_model": "claude-sonnet-5-5", "wbb_assistant_allow_writes": False}.items():
        monkeypatch.setattr(s, k, v)
    assistant.tool_definitions.cache_clear()
    assistant._models_cache.clear()
    yield s
    assistant.tool_definitions.cache_clear()
    assistant._models_cache.clear()


def run(script, text="hi"):
    return list(assistant.chat_gateway([{"role": "user", "content": text}], "claude-sonnet-5-5", transport=httpx.MockTransport(script)))


def test_base_url_must_be_https_unless_local():
    assert validate_base_url(" https://x.edu/v1/ ") == "https://x.edu/v1"
    assert validate_base_url("http://localhost:4000") == "http://localhost:4000"
    for bad in ("http://x.edu/v1", "ftp://x.edu", "x.edu/v1", ""):
        with pytest.raises(GatewayError):
            validate_base_url(bad)


def test_models_and_streamed_tool_arguments_across_chunks():
    script = Script(sse(delta(content="Look"), delta(content="ing"),
                        delta(tool_calls=[tool_call(0, "_gw_echo", '{"wo', id="c1")]),
                        delta(tool_calls=[tool_call(0, args='rd": "a"}')]),
                        delta(tool_calls=[tool_call(1, "_gw_echo", '{"word": "b"}', id="c2")]),
                        delta(finish="tool_calls"), usage={"prompt_tokens": 7, "completion_tokens": 3}))
    with Gateway(BASE, "k-test", transport=httpx.MockTransport(script)) as gw:
        assert gw.models() == ["claude-sonnet-5-5", "gpt-6-luna", "text-embedding-3-small"]
        events = list(gw.stream("m", [{"role": "user", "content": "x"}], [{"type": "function"}]))
    assert [v for k, v in events if k == "text"] == ["Look", "ing"]
    turn = events[-1][1]
    assert turn.tool_calls == [{"id": "c1", "name": "_gw_echo", "arguments": '{"word": "a"}'},
                               {"id": "c2", "name": "_gw_echo", "arguments": '{"word": "b"}'}]
    assert turn.finish == "tool_calls" and turn.usage["prompt_tokens"] == 7
    assert script.requests[0]["stream"] is True and script.requests[0]["tools"] == [{"type": "function"}]


def test_chat_loop_runs_tools_and_sends_no_anthropic_options(gw_settings):
    script = Script(
        sse(delta(tool_calls=[tool_call(0, "_gw_echo", '{"word": "a"}', id="c1"), tool_call(1, "_gw_echo", '{"word": "b"}', id="c2")]),
            delta(finish="tool_calls"), usage={"prompt_tokens": 10, "completion_tokens": 2}),
        sse(delta(content="Done."), delta(finish="stop"), usage={"prompt_tokens": 20, "completion_tokens": 4}))
    ev = run(script)
    assert [e["type"] for e in ev] == ["tool_start", "tool_start", "tool_end", "tool_end", "text", "done"]
    assert ev[2]["ok"] and ev[2]["preview"] == "echo:a" and ev[0]["input"] == {"word": "a"}
    assert ev[-1] == {"type": "done", "model": "claude-sonnet-5-5", "iterations": 2,
                      "usage": {"input": 30, "output": 6, "cache_read": 0, "cache_write": 0}}
    first, second = script.requests
    assert set(first) == {"model", "messages", "stream", "stream_options", "tools"}  # no thinking / cache / betas
    assert first["messages"][0]["role"] == "system" and "cache_control" not in json.dumps(first)
    names = {t["function"]["name"] for t in first["tools"]}
    assert "_gw_echo" in names and all(set(t["function"]) == {"name", "description", "parameters"} for t in first["tools"])
    assert [m["role"] for m in second["messages"][-3:]] == ["assistant", "tool", "tool"]
    assert second["messages"][-1] == {"role": "tool", "tool_call_id": "c2", "content": "echo:b"}


def test_write_tools_are_hidden_and_blocked_server_side(gw_settings):
    script = Script(sse(delta(tool_calls=[tool_call(0, "_gw_write", '{"word": "x"}', id="c1")]), delta(finish="tool_calls")),
                    sse(delta(content="I can't change that."), delta(finish="stop")))
    ev = run(script)
    assert "_gw_write" not in {t["function"]["name"] for t in script.requests[0]["tools"]}
    end = next(e for e in ev if e["type"] == "tool_end")
    assert end["ok"] is False and "switched off" in end["preview"]
    assert "label_player" not in {d["name"] for d in assistant.tool_definitions()}
    assert REGISTRY["_gw_write"].read_only is False


def test_bad_json_arguments_go_back_to_the_model(gw_settings):
    script = Script(sse(delta(tool_calls=[tool_call(0, "_gw_echo", '{"word": ', id="c1")]), delta(finish="tool_calls")),
                    sse(delta(content="ok"), delta(finish="stop")))
    ev = run(script)
    assert next(e for e in ev if e["type"] == "tool_end")["ok"] is False
    assert "INVALID_INPUT" in script.requests[1]["messages"][-1]["content"]


@pytest.mark.parametrize("status,body,expect", [
    (401, {"error": {"message": "bad key"}}, "rejected this API key"),
    (429, {"error": {"message": "budget exceeded"}}, "budget"),
    (404, {"error": {"message": "no model"}}, "no such model"),
    (500, {}, "Gateway error 500"),
])
def test_gateway_errors_become_one_readable_error_event(gw_settings, status, body, expect):
    ev = run(Script(httpx.Response(status, json=body)))
    assert [e["type"] for e in ev] == ["error"] and expect in ev[0]["message"]


def test_retries_without_usage_option_when_the_backend_rejects_it(gw_settings):
    script = Script(httpx.Response(400, json={"error": {"message": "unknown field stream_options"}}),
                    sse(delta(content="hi"), delta(finish="stop")))
    ev = run(script)
    assert [e["type"] for e in ev] == ["text", "done"] and "stream_options" not in script.requests[1]


def test_length_limit_and_dropped_connection(gw_settings):
    assert any(e["type"] == "notice" for e in run(Script(sse(delta(content="a"), delta(finish="length")))))

    def boom(request):
        raise httpx.ConnectError("down")

    ev = list(assistant.chat_gateway([{"role": "user", "content": "x"}], "m", transport=httpx.MockTransport(boom)))
    assert ev[0]["type"] == "error" and "Couldn't reach the model gateway" in ev[0]["message"]


def test_check_reports_whether_a_model_can_call_tools():
    yes = Script(sse(delta(tool_calls=[tool_call(0, "ping", '{"word":"ok"}', id="c")]), delta(finish="tool_calls")))
    no = Script(sse(delta(content="ok"), delta(finish="stop")))
    for script, want in ((yes, True), (no, False)):
        with Gateway(BASE, "k-test", transport=httpx.MockTransport(script)) as gw:
            assert gw.check("m")["tool_calling"] is want


# ---- one-time sign-in --------------------------------------------------------

@pytest.fixture
def env_file(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# mine\nSYNERGY_CLIENT_ID=old\nSCRAPE_DELAY_SECONDS=2.0\n")
    monkeypatch.setenv("WBB_ENV_FILE", str(f))
    for k in ("SYNERGY_CLIENT_ID", "SYNERGY_CLIENT_SECRET", "WBB_AI_PROVIDER", "WBB_AI_BASE_URL", "WBB_AI_API_KEY",
              "WBB_AI_MODEL", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENAI_API_BASE"):
        monkeypatch.setenv(k, "")  # restored after the test; save() overwrites these
    yield f
    monkeypatch.undo()
    local_settings.reload()


@pytest.fixture
def api():
    from app.api.main import app

    return TestClient(app)


def test_save_replaces_keys_keeps_the_rest_and_is_private(env_file):
    local_settings.save({"SYNERGY_CLIENT_ID": "new", "SYNERGY_CLIENT_SECRET": "s3"})
    assert env_file.read_text() == "# mine\nSYNERGY_CLIENT_ID=new\nSCRAPE_DELAY_SECONDS=2.0\nSYNERGY_CLIENT_SECRET=s3\n"
    assert oct(env_file.stat().st_mode)[-3:] == "600"
    assert get_settings().synergy_client_id == "new"
    with pytest.raises(ValueError):
        local_settings.save({"SYNERGY_CLIENT_ID": "a\nINJECTED=1"})


def test_synergy_sign_in_is_tested_then_saved_and_never_echoed(env_file, api, monkeypatch):
    from app.sources import synergy

    seen = {}

    def token(self):
        seen["creds"] = (self.s.synergy_client_id, self.s.synergy_client_secret)
        if self.s.synergy_client_secret != "right":
            raise synergy.SynergyError("token request failed (400)")
        return "t"

    monkeypatch.setattr(synergy.SynergyClient, "_access_token", token)
    monkeypatch.setattr(synergy.SynergyClient, "ping", lambda self: 0.4)
    bad = api.post("/api/settings/synergy", json={"client_id": "id1", "client_secret": "wrong"})
    assert bad.status_code == 400 and "Nothing was saved" in bad.json()["detail"]
    assert "id1" not in env_file.read_text()
    ok = api.post("/api/settings/synergy", json={"client_id": " id1 ", "client_secret": "right"})
    assert ok.status_code == 200 and ok.json()["synergy"]["configured"] is True and seen["creds"] == ("id1", "right")
    assert "SYNERGY_CLIENT_SECRET=right" in env_file.read_text()
    assert "right" not in ok.text and "right" not in api.get("/api/settings").text


def test_settings_are_refused_from_other_websites_and_machines(env_file, api):
    assert api.get("/api/settings", headers={"origin": "https://evil.example"}).status_code == 403
    assert api.post("/api/settings/synergy", json={"client_id": "a", "client_secret": "b"},
                    headers={"origin": "https://evil.example"}).status_code == 403
    assert api.get("/api/settings", headers={"origin": "http://localhost:5173"}).status_code == 200
    from app.api.main import app

    assert TestClient(app, client=("10.0.0.5", 5000)).get("/api/settings").status_code == 403


def test_gateway_sign_in_requires_a_model_that_calls_tools(env_file, api, monkeypatch):
    from app.providers import gateway

    real = gateway.Gateway
    calls_tools = {"claude-sonnet-5-5": True, "gpt-6-luna": False}

    def fake(base, key, **kw):
        def handler(request):
            if request.url.path.endswith("/models"):
                return httpx.Response(200, json={"data": [{"id": m} for m in calls_tools]}) if key == "k-test" \
                    else httpx.Response(401, json={"error": {"message": "bad"}})
            body = json.loads(request.content)
            return sse(delta(tool_calls=[tool_call(0, "ping", "{}", id="c")]), delta(finish="tool_calls")) \
                if calls_tools[body["model"]] else sse(delta(content="ok"), delta(finish="stop"))
        return real(base, key, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(gateway, "Gateway", fake)
    post = lambda **b: api.post("/api/settings/ai", json={"provider": "gateway", "base_url": BASE, **b})
    assert post(api_key="nope").status_code == 400
    weak = post(api_key="k-test", model="gpt-6-luna")
    assert weak.status_code == 400 and "did not call a tool" in weak.json()["detail"] and "WBB_AI" not in env_file.read_text()
    ok = post(api_key="k-test")
    assert ok.status_code == 200 and ok.json()["ai"] == {"provider": "gateway", "anthropic_key_set": False,
                                                          "gateway_key_set": True, "base_url": BASE, "model": "claude-sonnet-5-5"}
    assert "k-test" not in ok.text and "WBB_AI_API_KEY=k-test" in env_file.read_text()
    assert get_settings().ai_provider == "gateway"
    assert api.get("/api/assistant/models").json()["provider"] == "gateway"


def test_toolkit_env_names_are_accepted_as_they_are(tmp_path, monkeypatch):
    from app.config import Settings

    f = tmp_path / ".env"
    f.write_text(f"OPENAI_API_KEY=k-um\nOPENAI_API_BASE={BASE}\n")
    for k in ("WBB_AI_PROVIDER", "WBB_AI_BASE_URL", "WBB_AI_API_KEY", "OPENAI_API_KEY", "OPENAI_API_BASE"):
        monkeypatch.delenv(k, raising=False)
    s = Settings(_env_file=f)
    assert (s.wbb_ai_api_key, s.wbb_ai_base_url, s.ai_provider) == ("k-um", BASE, "gateway")
    assert Settings(_env_file=tmp_path / "none").ai_provider == "anthropic"
