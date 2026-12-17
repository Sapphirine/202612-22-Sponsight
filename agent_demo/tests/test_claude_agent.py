"""No network calls: simulate Anthropic responses while exercising the real query tools."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import anthropic
import httpx2 as httpx
import pytest

from agent_demo.claude_agent import (AgentError, ClaudeAgent, SYSTEM_PROMPT, claude_tool_definitions,
                                     compact_history, load_api_key)
from agent_demo.tools import QueryTools, TOOL_DEFINITIONS


def text_block(t):
    return SimpleNamespace(type="text", text=t)


def tool_block(name, args, id_="tu_1"):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=args)


def resp(*blocks, stop="end_turn"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop)


def client_with(*responses):
    create = Mock(side_effect=list(responses))
    return SimpleNamespace(messages=SimpleNamespace(create=create))


def test_tool_definitions_converted():
    defs = claude_tool_definitions()
    assert len(defs) == len(TOOL_DEFINITIONS) == 6
    assert defs[0]["name"] == "find_employers" and "input_schema" in defs[0] and "parameters" not in defs[0]
    defs[0]["input_schema"]["properties"].clear()
    assert TOOL_DEFINITIONS[0]["parameters"]["properties"]  # original untouched


def test_prompt_has_wording_rules():
    assert "N of M US posts" in SYSTEM_PROMPT and "Likely yes" in SYSTEM_PROMPT


def test_tool_loop_returns_answer_trace_and_history():
    client = client_with(
        resp(tool_block("find_employers", {"query": "Airbnb"}), stop="tool_use"),
        resp(tool_block("get_employer_profile", {"board": "airbnb"}, "tu_2"), stop="tool_use"),
        resp(text_block("Airbnb filed 1,054 LCAs in FY2022-2026.")),
    )
    progress = []
    result = ClaudeAgent(client).answer("Does Airbnb sponsor?", on_tool=progress.append)
    assert progress == ["find_employers", "get_employer_profile"]
    assert [t["tool"] for t in result["trace"]] == progress
    assert isinstance(result["trace"][0]["arguments"], str)
    assert result["answer"].startswith("Airbnb filed")
    assert set(result["evidence"]) >= {"posts", "sources", "scopes", "caveats"}
    # second request carries the tool_use and a matching tool_result
    second = client.messages.create.call_args_list[1].kwargs["messages"]
    assert second[1]["role"] == "assistant" and second[1]["content"][0]["type"] == "tool_use"
    assert second[2]["role"] == "user" and second[2]["content"][0]["tool_use_id"] == "tu_1"
    json.loads(second[2]["content"][0]["content"])
    # history round-trips into the next question
    nxt = client_with(resp(tool_block("get_analysis_summary", {}, "tu_9"), stop="tool_use"),
                      resp(text_block("ok")))
    r2 = ClaudeAgent(nxt).answer("And overall?", history=result["history"])
    sent = nxt.messages.create.call_args_list[0].kwargs["messages"]
    assert sent[0]["content"] == "Does Airbnb sponsor?" and sent[-1]["content"] == "And overall?"
    assert r2["answer"] == "ok"


def test_unknown_tool_is_handled_not_executed():
    client = client_with(resp(tool_block("delete_everything", {}), stop="tool_use"), resp(text_block("done")))
    result = ClaudeAgent(client).answer("hi")
    assert result["trace"][0]["result"]["status"] != "ok"


def test_no_tool_call_retries_then_gives_helpful_error():
    client = client_with(resp(text_block("Sure, they sponsor.")), resp(text_block("Sure, they sponsor.")))
    with pytest.raises(AgentError) as e:
        ClaudeAgent(client).answer("Can you guarantee Airbnb will sponsor me?")
    assert "can't answer" in str(e.value) and "did not query" not in str(e.value)
    assert client.messages.create.call_count == 2


def test_tool_round_limit():
    loops = [resp(tool_block("get_analysis_summary", {}, f"tu_{i}"), stop="tool_use") for i in range(10)]
    with pytest.raises(AgentError):
        ClaudeAgent(client_with(*loops), max_tool_rounds=2).answer("loop")


def test_max_tokens_is_an_error():
    with pytest.raises(AgentError):
        ClaudeAgent(client_with(resp(text_block("x"), stop="max_tokens"))).answer("q")


def test_question_validation():
    for bad in ("", "   ", "x" * 4001, None):
        with pytest.raises(AgentError):
            ClaudeAgent(client_with()).answer(bad)


def _api_error(cls, status, msg="boom"):
    r = httpx.Response(status, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    return cls(msg, response=r, body=None)


@pytest.mark.parametrize("exc,needle", [
    (_api_error(anthropic.AuthenticationError, 401), "rejected the API key"),
    (_api_error(anthropic.RateLimitError, 429), "rate limit"),
    (_api_error(anthropic.BadRequestError, 400, "Your credit balance is too low"), "credit balance"),
    (_api_error(anthropic.InternalServerError, 500), "temporarily unavailable"),
])
def test_errors_mapped_without_leaking_payload(exc, needle):
    create = Mock(side_effect=exc)
    agent = ClaudeAgent(SimpleNamespace(messages=SimpleNamespace(create=create)))
    with pytest.raises(AgentError) as e:
        agent.answer("q")
    assert needle in str(e.value)


def test_thinking_param_fallback():
    bad = _api_error(anthropic.BadRequestError, 400, "thinking is not supported")
    create = Mock(side_effect=[bad, resp(tool_block("get_analysis_summary", {}), stop="tool_use"), resp(text_block("fine"))])
    result = ClaudeAgent(SimpleNamespace(messages=SimpleNamespace(create=create))).answer("q")
    assert result["answer"] == "fine"
    assert "thinking" not in create.call_args_list[1].kwargs


def test_compact_history_keeps_whole_turns():
    h = []
    for i in range(6):
        h += [{"role": "user", "content": f"q{i}"},
              {"role": "assistant", "content": [{"type": "tool_use", "id": f"t{i}", "name": "x", "input": {}}]},
              {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": "{}"}]},
              {"role": "assistant", "content": [{"type": "text", "text": "a"}]}]
    out = compact_history(h, max_turns=2)
    assert out[0]["content"] == "q4" and len(out) == 8
    with pytest.raises(AgentError):
        compact_history([{"role": "assistant", "content": "x"}])


def test_key_only_from_environment(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(AgentError):
        load_api_key()
    monkeypatch.setenv("ANTHROPIC_API_KEY", " k ")
    assert load_api_key() == "k"


def test_first_round_forces_a_tool_call_then_returns_to_auto():
    client = client_with(resp(tool_block("find_employers", {"query": "Lucid"})),
                         resp(text_block("Likely yes - Lucid.")))
    ClaudeAgent(client, tools=QueryTools()).answer("lucid会支持sponsor吗")
    first, second = (c.kwargs["tool_choice"]["type"] for c in client.messages.create.call_args_list)
    assert first == "any" and second == "auto"
