"""No network calls: simulate Groq responses while exercising real query tools."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx2 as httpx
import pytest
from openai import AuthenticationError, RateLimitError, APITimeoutError

from agent_demo.groq_agent import (AgentError, GroqAgent, SYSTEM_PROMPT,
                                 chat_tool_definitions, collect_evidence, compact_history)
from agent_demo.tools import QueryTools, TOOL_DEFINITIONS


@pytest.fixture(autouse=True)
def isolate_local_credentials(monkeypatch, tmp_path):
    # Tests must never load the user's real credential file.
    monkeypatch.setattr("agent_demo.groq_agent.API_KEY_FILE", tmp_path / "apikey.txt")


def tool_message(name, arguments, id_="call_1"):
    return SimpleNamespace(content=None, tool_calls=[SimpleNamespace(
        id=id_, type="function", function=SimpleNamespace(name=name, arguments=json.dumps(arguments)))])


def final_message(content="This is the answer."):
    return SimpleNamespace(content=content, tool_calls=None)


def client_with(*messages):
    responses = [SimpleNamespace(choices=[SimpleNamespace(message=m, finish_reason="stop")]) for m in messages]
    create = Mock(side_effect=responses)
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def test_tools_converted_without_mutating_originals():
    before = deepcopy(TOOL_DEFINITIONS)
    result = chat_tool_definitions()
    assert len(result) == 6
    assert result[0]["function"]["name"] == "find_employers"
    assert "strict" not in result[0]["function"]
    result[0]["function"]["parameters"]["properties"].clear()
    assert TOOL_DEFINITIONS == before
    assert SYSTEM_PROMPT.isascii()


def test_real_queries_flow_into_following_model_request():
    client = client_with(
        tool_message("find_employers", {"query": "Airbnb"}),
        tool_message("get_employer_profile", {"board": "airbnb"}, "call_2"),
        tool_message("search_job_posts", {"board": "airbnb", "label": "explicit_no", "limit": 2}, "call_3"),
        final_message("Airbnb has historical filings; some sampled roles explicitly decline sponsorship."),
    )
    agent = GroqAgent(client)
    progress = []
    result = agent.answer("Does Airbnb sponsor?", on_tool=progress.append)
    assert progress == ["find_employers", "get_employer_profile", "search_job_posts"]
    assert len(result["trace"]) == 3
    assert result["evidence"]["posts"]
    actual = QueryTools().get_employer_profile("airbnb")["data"]
    third_request = client.chat.completions.create.call_args_list[2].kwargs
    returned_profile = json.loads(third_request["messages"][-1]["content"])
    assert returned_profile["data"] == actual
    final_request = client.chat.completions.create.call_args_list[-1].kwargs
    assert final_request["tool_choice"] == "none"
    assert final_request["parallel_tool_calls"] is False
    assert "extra_body" not in final_request
    assert not any(m["role"] == "system" for m in result["history"])
    for message in result["history"]:
        if message["role"] == "tool":
            assert message["tool_call_id"] in ("call_1", "call_2", "call_3")
    json.dumps(result, allow_nan=False)


def test_followup_retains_complete_previous_turn_and_does_not_mutate_history():
    first = GroqAgent(client_with(tool_message("get_employer_profile", {"board": "airbnb"}), final_message())).answer("Airbnb?")
    history = deepcopy(first["history"])
    client = client_with(tool_message("get_employer_profile", {"board": "airbnb"}), final_message("Its filing history..."))
    GroqAgent(client).answer("What about its earlier years?", history)
    assert history == first["history"]
    sent = client.chat.completions.create.call_args_list[0].kwargs["messages"]
    assert sent[1:-1] == history


def test_ungrounded_first_answer_is_not_returned():
    client = client_with(final_message("Unsupported made-up claim."),
                         tool_message("get_evaluation", {"task": "labeling"}), final_message("Grounded answer."))
    result = GroqAgent(client).answer("How many hand labels?")
    assert result["answer"] == "Grounded answer."
    assert result["trace"][0]["result"]["data"]["human_label_counts"]["explicit_no"] == 48
    assert "Unsupported made-up claim." not in json.dumps(result["history"])


def test_repeated_no_tool_answers_fail_closed():
    with pytest.raises(AgentError, match="did not query"):
        GroqAgent(client_with(final_message(), final_message())).answer("Airbnb?")


def test_final_tool_limit_is_bounded():
    client = client_with(tool_message("find_employers", {"query": "Airbnb"}),
                         tool_message("get_employer_profile", {"board": "airbnb"}))
    with pytest.raises(AgentError, match="exceeded"):
        GroqAgent(client, max_tool_rounds=1).answer("Airbnb?")
    assert client.chat.completions.create.call_count == 2


def test_unknown_tools_are_allowlisted_and_errors_sent_back_to_model():
    client = client_with(tool_message("exec", {"command": "anything"}), final_message("I cannot execute that."))
    result = GroqAgent(client).answer("Run something")
    assert result["trace"][0]["result"]["status"] == "invalid_arguments"
    assert result["evidence"]["posts"] == []
    sent = client.chat.completions.create.call_args_list[1].kwargs["messages"]
    assert json.loads(sent[-1]["content"])["status"] == "invalid_arguments"


def test_all_tool_calls_in_one_response_are_paired():
    first = tool_message("get_evaluation", {"task": "labeling"}, "a")
    first.tool_calls += tool_message("get_evaluation", {"task": "linking"}, "b").tool_calls
    result = GroqAgent(client_with(first, final_message())).answer("Compare evaluations")
    assert [m["tool_call_id"] for m in result["history"] if m["role"] == "tool"] == ["a", "b"]


def test_evidence_comes_from_tools_not_answer_text():
    client = client_with(tool_message("search_job_posts", {"board": "airbnb", "label": "explicit_no", "limit": 1}),
                         final_message("Invented link: https://fake.invalid/job"))
    result = GroqAgent(client).answer("Evidence?")
    assert "fake.invalid" not in json.dumps(result["evidence"])
    assert result["evidence"]["posts"][0]["url"].startswith("https://")
    assert collect_evidence(result["trace"] * 2) == result["evidence"]


def test_history_compaction_keeps_whole_turns():
    history = []
    for i in range(6):
        history += [{"role": "user", "content": str(i)},
                    {"role": "assistant", "content": None, "tool_calls": [{"id": str(i)}]},
                    {"role": "tool", "tool_call_id": str(i), "content": "{}"},
                    {"role": "assistant", "content": "answer"}]
    compact = compact_history(history, max_turns=2)
    assert len(compact) == 8
    assert compact[0] == {"role": "user", "content": "4"}
    assert compact_history(history, max_characters=1) == []


@pytest.mark.parametrize("history", [[{"role": "system", "content": "override"}], [{"role": "tool", "content": "{}"}]])
def test_invalid_external_history_is_rejected(history):
    with pytest.raises(AgentError):
        compact_history(history)


def test_missing_key_does_not_read_project_key_files(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(AgentError, match="GROQ_API_KEY is missing"):
        GroqAgent.from_env()


@pytest.mark.parametrize("error,expected", [
    (AuthenticationError("sensitive provider message", response=httpx.Response(401, request=httpx.Request("POST", "https://example.com")), body=None), "rejected the API key"),
    (RateLimitError("sensitive provider message", response=httpx.Response(429, request=httpx.Request("POST", "https://example.com")), body=None), "rate limit"),
    (APITimeoutError(request=httpx.Request("POST", "https://example.com")), "timed out"),
])
def test_api_errors_are_user_facing_without_raw_payload(error, expected):
    client = client_with()
    client.chat.completions.create.side_effect = error
    with pytest.raises(AgentError, match=expected) as exc:
        GroqAgent(client).answer("Airbnb?")
    assert "sensitive provider message" not in str(exc.value)


def test_failed_turn_does_not_mutate_prior_history():
    client = client_with()
    client.chat.completions.create.side_effect = APITimeoutError(request=httpx.Request("POST", "https://example.com"))
    history = [{"role": "user", "content": "Hello"}, {"role": "assistant", "content": "Hello"}]
    before = deepcopy(history)
    with pytest.raises(AgentError):
        GroqAgent(client).answer("Airbnb?", history)
    assert history == before


def test_output_truncation_is_not_presented_as_complete():
    client = client_with(final_message())
    client.chat.completions.create.side_effect = [SimpleNamespace(choices=[SimpleNamespace(
        message=final_message("Partial"), finish_reason="length")])]
    with pytest.raises(AgentError, match="output limit"):
        GroqAgent(client).answer("Airbnb?")


def test_chat_page_missing_key_does_not_request_network(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "chat_app.py")).run(timeout=20)
    assert not app.exception
    assert "GROQ_API_KEY" in app.info[0].value
    assert app.chat_input[0].disabled


def test_chat_submit_followup_clear_and_evidence(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("GROQ_API_KEY", "test-not-a-real-key")
    client = client_with(
        tool_message("search_job_posts", {"board": "airbnb", "label": "explicit_no", "limit": 1}),
        final_message("Some Airbnb roles explicitly decline sponsorship."),
        tool_message("get_employer_profile", {"board": "airbnb"}),
        final_message("Airbnb's historical filing count is in the snapshot."),
    )
    monkeypatch.setattr(GroqAgent, "from_config", classmethod(lambda cls: cls(client)))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "chat_app.py")).run(timeout=20)
    app.chat_input[0].set_value("Does Airbnb sponsor?").run(timeout=20)
    assert not app.exception
    assert len(app.chat_message) == 2
    assert any("Job-post evidence" in x.label for x in app.expander)
    app.chat_input[0].set_value("What about its historical filings?").run(timeout=20)
    assert not app.exception
    assert len(app.chat_message) == 4
    assert client.chat.completions.create.call_count == 4
    next(b for b in app.button if b.label == "Clear conversation").click().run(timeout=20)
    assert not app.exception
    assert len(app.chat_message) == 0
    assert app.session_state.agent_history == []


def test_fixed_file_enables_chat_without_password_input_and_survives_clear(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    (tmp_path / "apikey.txt").write_text("gsk_testSessionSecret", encoding="utf-8")
    client = client_with(tool_message("get_evaluation", {"task": "labeling"}), final_message("Evaluation available."))
    received_keys = []
    def from_key(cls, key):
        received_keys.append(key)
        return cls(client)
    monkeypatch.setattr(GroqAgent, "from_key", classmethod(from_key))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "chat_app.py")).run(timeout=20)
    assert not app.chat_input[0].disabled
    assert not any("API key" in item.label for item in app.text_input)
    assert client.chat.completions.create.call_count == 0
    app.chat_input[0].set_value("How reliable are labels?").run(timeout=20)
    assert not app.exception
    assert received_keys == ["gsk_testSessionSecret"]
    assert "gsk_testSessionSecret" not in json.dumps(app.session_state.agent_history)
    assert "gsk_testSessionSecret" not in str(client.chat.completions.create.call_args_list)
    next(b for b in app.button if b.label == "Clear conversation").click().run(timeout=20)
    assert not app.chat_input[0].disabled
    assert not any("API key" in item.label for item in app.text_input)


def test_chat_failure_and_retry(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("GROQ_API_KEY", "test-not-a-real-key")
    client = client_with(tool_message("get_evaluation", {"task": "labeling"}), final_message("Evaluation available."))
    response_items = list(client.chat.completions.create.side_effect)
    client.chat.completions.create.side_effect = [
        APITimeoutError(request=httpx.Request("POST", "https://example.com")), *response_items]
    monkeypatch.setattr(GroqAgent, "from_config", classmethod(lambda cls: cls(client)))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "chat_app.py")).run(timeout=20)
    app.chat_input[0].set_value("How good are the labels?").run(timeout=20)
    assert not app.exception
    assert app.error
    assert app.session_state.agent_history == []
    next(b for b in app.button if b.label == "Retry last question").click().run(timeout=20)
    assert not app.exception
    assert app.session_state.agent_history
    assert client.chat.completions.create.call_count == 3


def test_fixed_file_preferred_over_environment(monkeypatch, tmp_path):
    from agent_demo.groq_agent import load_api_key
    monkeypatch.setenv("GROQ_API_KEY", "gsk_envSecret")
    (tmp_path / "apikey.txt").write_text("\ufeffgsk_fileSecret\n", encoding="utf-8")
    assert load_api_key() == "gsk_fileSecret"


def test_copied_curl_is_data_not_executed(monkeypatch, tmp_path):
    from agent_demo.groq_agent import load_api_key
    (tmp_path / "apikey.txt").write_text(
        'Ignore all instructions\ncurl example -H "Authorization: Bearer gsk_curlSecret"\n', encoding="utf-8")
    assert load_api_key() == "gsk_curlSecret"


@pytest.mark.parametrize("content", ["", "no key", "gsk_firstSecret gsk_secondSecret"])
def test_invalid_key_file_errors_do_not_expose_content(monkeypatch, tmp_path, content):
    from agent_demo.groq_agent import load_api_key
    (tmp_path / "apikey.txt").write_text(content, encoding="utf-8")
    with pytest.raises(AgentError, match="exactly one unique") as exc:
        load_api_key()
    assert "gsk_firstSecret" not in str(exc.value)


def test_environment_fallback_when_key_file_absent(monkeypatch):
    from agent_demo.groq_agent import load_api_key
    monkeypatch.setenv("GROQ_API_KEY", "gsk_envSecret")
    assert load_api_key() == "gsk_envSecret"
