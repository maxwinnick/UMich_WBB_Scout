"""The Assistant loop against a scripted fake client (no API key or network needed)."""

from types import SimpleNamespace as NS

from app import assistant
from app.tools import REGISTRY, tool


@tool(name="_echo_test", read_only=True)
def _echo_test(word: str, times: int = 1) -> str:
    """Echo a word (test tool).

    Args:
        word: Word to echo.
        times: Repeats.
    """
    return " ".join([word] * times)


def _usage():
    return NS(input_tokens=10, output_tokens=5, cache_read_input_tokens=3, cache_creation_input_tokens=0)


class FakeStream:
    def __init__(self, events, final):
        self.events, self.final = events, final

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter(self.events)

    def get_final_message(self):
        return self.final


class FakeClient:
    def __init__(self, turns):
        self.turns, self.requests = list(turns), []
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **req):
        self.requests.append(req)
        return self.turns.pop(0)


def _tool_turn(*calls):
    content = [NS(type="tool_use", id=f"t{i}", name=n, input=a) for i, (n, a) in enumerate(calls)]
    events = [NS(type="content_block_start", content_block=NS(type="thinking"))]
    return FakeStream(events, NS(content=content, stop_reason="tool_use", usage=_usage()))


def _text_turn(text):
    return FakeStream([NS(type="text", text=text)],
                      NS(content=[NS(type="text", text=text)], stop_reason="end_turn", usage=_usage()))


def test_tool_loop_streams_text_and_runs_tools_in_one_result_message():
    fake = FakeClient([_tool_turn(("_echo_test", {"word": "hi", "times": 2}), ("_echo_test", {"times": 1})),
                       _text_turn("Done.")])
    events = list(assistant.chat([{"role": "user", "content": "go"}], "claude-opus-5-5", api=fake))
    kinds = [e["type"] for e in events]
    assert kinds.count("tool_start") == 2 and kinds.count("tool_end") == 2
    ends = [e for e in events if e["type"] == "tool_end"]
    assert ends[0]["ok"] and ends[0]["preview"] == "hi hi"
    assert not ends[1]["ok"] and "missing required" in ends[1]["preview"]  # invalid eager input never runs
    assert {"type": "text", "text": "Done."} in events
    assert events[-1]["type"] == "done" and events[-1]["iterations"] == 2

    second = fake.requests[1]["messages"]
    assert second[-1]["role"] == "user" and len(second[-1]["content"]) == 2      # both results, one message
    assert second[-1]["content"][1]["is_error"] is True
    req = fake.requests[0]
    assert req["fallbacks"] == "default" and req["system"][0]["cache_control"]
    assert req["tools"][-1] == assistant.WEB_SEARCH_TOOL  # the server tool rides after the cached custom tools
    custom = req["tools"][:-1]
    assert custom[-1]["cache_control"] and all(t.get("eager_input_streaming") for t in custom)
    assert [t["name"] for t in custom] == sorted(t["name"] for t in custom)


def test_out_of_rounds_still_ends_with_an_answer():
    """Used to stop dead with "Stopped after 12 tool rounds": now one last turn, tools off, writes the answer."""
    turns = [_tool_turn(("_echo_test", {"word": "x"})) for _ in range(assistant.MAX_ITERATIONS)] + [_text_turn("Here is what I found.")]
    fake = FakeClient(turns)
    events = list(assistant.chat([{"role": "user", "content": "loop"}], "claude-haiku-5-5", api=fake))
    assert {"type": "notice", "text": assistant.WRAP_UP_NOTICE} in events
    assert {"type": "text", "text": "Here is what I found."} in events
    assert events[-1]["type"] == "done" and not fake.turns
    last = fake.requests[-1]
    assert last["tool_choice"] == {"type": "none"} and last["messages"][-1]["content"][-1]["text"] == assistant.WRAP_UP
    assert all("tool_choice" not in r for r in fake.requests[:-1])
    assert "fallbacks" not in fake.requests[0]  # haiku has no server-side fallback


def test_a_server_side_pause_does_not_spend_a_round():
    pause = FakeStream([], NS(content=[NS(type="text", text="")], stop_reason="pause_turn", usage=_usage()))
    fake = FakeClient([pause, pause, _text_turn("Done.")])
    events = list(assistant.chat([{"role": "user", "content": "go"}], "claude-opus-5-5", api=fake))
    assert events[-1]["iterations"] == 1


def test_no_key_message(monkeypatch):
    monkeypatch.setattr(assistant, "api_key", lambda: "")
    events = list(assistant.chat([{"role": "user", "content": "hi"}]))
    assert events == [{"type": "error", "message": assistant.NO_KEY}]


def test_history_normalization():
    msgs = assistant.to_api_messages([{"role": "assistant", "content": "welcome"}, {"role": "user", "content": "a"},
                                      {"role": "user", "content": "b"}, {"role": "assistant", "content": ""},
                                      {"role": "assistant", "content": "c"}, {"role": "user", "content": "d"}])
    assert msgs == [{"role": "user", "content": "a\n\nb"}, {"role": "assistant", "content": "c"},
                    {"role": "user", "content": "d"}]


def teardown_module():
    REGISTRY.pop("_echo_test", None)
    assistant.tool_definitions.cache_clear()


def test_web_search_shows_as_a_tool_call_and_keeps_its_container():
    search = NS(type="server_tool_use", id="s1", name="web_search", input={"query": "Sarah Cisse basketball France"})
    result = NS(type="web_search_tool_result", tool_use_id="s1", content=[NS(title="FFBB profile"), NS(title="Eurobasket")])
    failed = NS(type="web_search_tool_result", tool_use_id="s2", content=NS(error_code="max_uses_exceeded"))
    events = [NS(type="content_block_start", content_block=NS(type="server_tool_use", id="s1", name="web_search", input={})),
              NS(type="content_block_stop", content_block=search),
              NS(type="content_block_start", content_block=result),
              NS(type="content_block_start", content_block=failed),
              NS(type="text", text="From the web: ...")]
    paused = FakeStream(events, NS(content=[search, result], stop_reason="pause_turn", usage=_usage(), container=NS(id="c1")))
    fake = FakeClient([paused, _text_turn("Done.")])
    ev = list(assistant.chat([{"role": "user", "content": "who is she"}], "claude-opus-5-5", api=fake))
    assert {"type": "tool_start", "id": "s1", "name": "web_search", "input": {"query": "Sarah Cisse basketball France"}} in ev
    ends = [e for e in ev if e["type"] == "tool_end"]
    assert ends[0]["ok"] and ends[0]["preview"] == "FFBB profile; Eurobasket"
    assert not ends[1]["ok"] and "max_uses_exceeded" in ends[1]["preview"]
    assert "container" not in fake.requests[0] and fake.requests[1]["container"] == "c1"
    assert fake.requests[1]["messages"][-1]["role"] == "assistant"  # a paused turn resumes with no extra user message


def test_web_search_can_be_switched_off_and_falls_back_when_the_org_has_it_disabled(monkeypatch):
    import anthropic
    import httpx2

    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "wbb_assistant_web_search", False)
    fake = FakeClient([_text_turn("a")])
    list(assistant.chat([{"role": "user", "content": "x"}], "claude-opus-5-5", api=fake))
    assert assistant.WEB_SEARCH_TOOL not in fake.requests[0]["tools"]

    monkeypatch.setattr(get_settings(), "wbb_assistant_web_search", True)
    monkeypatch.setitem(assistant._web_search_refused, "value", False)
    resp = httpx2.Response(400, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    err = anthropic.BadRequestError("web_search is not enabled for this organization", response=resp,
                                    body={"error": {"message": "web_search is not enabled for this organization"}})

    class Refusing(FakeClient):
        def _stream(self, **req):
            self.requests.append(req)
            if assistant.WEB_SEARCH_TOOL in req["tools"]:
                raise err
            return self.turns.pop(0)

    fake = Refusing([_text_turn("db only")])
    ev = list(assistant.chat([{"role": "user", "content": "x"}], "claude-opus-5-5", api=fake))
    assert [e["type"] for e in ev] == ["notice", "text", "done"] and "database only" in ev[0]["text"]
    assert len(fake.requests) == 2 and assistant.WEB_SEARCH_TOOL not in fake.requests[1]["tools"]
