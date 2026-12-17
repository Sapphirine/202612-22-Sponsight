"""Unified UI acceptance tests. No actual model API calls are made."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from agent_demo.dashboard import VIEWS, employer_frame
from agent_demo.data_access import DEFAULT_DATA_DIR, DataAccessError, DataStore
from agent_demo.groq_agent import GroqAgent

APP = str(Path(__file__).resolve().parents[1] / "chat_app.py")


@pytest.fixture
def app_without_api(monkeypatch, tmp_path):
    monkeypatch.setattr("agent_demo.groq_agent.API_KEY_FILE", tmp_path / "missing.txt")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    return AppTest.from_file(APP).run(timeout=25)


def widget(app, kind, key):
    return next(item for item in getattr(app, kind) if item.key == key)


def mock_agent_client():
    call = SimpleNamespace(id="profile_call", type="function", function=SimpleNamespace(
        name="get_employer_profile", arguments=json.dumps({"board": "airbnb"})))
    messages = [SimpleNamespace(content=None, tool_calls=[call]),
                SimpleNamespace(content="Airbnb's historical filings are recorded in the dataset.", tool_calls=None)]
    responses = [SimpleNamespace(choices=[SimpleNamespace(message=m, finish_reason="stop")]) for m in messages]
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=Mock(side_effect=responses))))


def test_unified_page_uses_current_root_data_and_works_without_model_key(app_without_api):
    app = app_without_api
    assert not app.exception
    assert app.chat_input[0].disabled
    expected = len(DataStore().posts)
    assert any(item.label == "US job posts" and item.value == f"{expected:,}" for item in app.metric)
    assert app.session_state.dashboard_tools.store.data_dir == DEFAULT_DATA_DIR
    assert "sponsight_code4update" not in str(app.session_state.dashboard_tools.store.data_dir)
    assert len(app.get("plotly_chart")) == 2


@pytest.mark.parametrize("view", VIEWS)
def test_every_research_view_renders_without_api(app_without_api, view):
    app = app_without_api
    widget(app, "radio", "research_view").set_value(view).run(timeout=25)
    assert not app.exception
    assert app.chat_input[0].disabled
    assert len(app.get("plotly_chart")) >= 2
    assert app.session_state.chat_messages == []


def test_all_wage_populations_including_missing_level_breakdown(app_without_api):
    app = app_without_api
    widget(app, "radio", "research_view").set_value("Wage levels").run(timeout=25)
    populations = app.session_state.dashboard_tools.store.read_json("q4_wage_levels.json")["season_AprJun"]
    for population in populations:
        widget(app, "selectbox", "wage_population").set_value(population).run(timeout=25)
        assert not app.exception
        assert len(app.get("plotly_chart")) == 2


def test_post_filters_have_empty_state_without_disabling_chat(monkeypatch, tmp_path):
    monkeypatch.setattr("agent_demo.groq_agent.API_KEY_FILE", tmp_path / "missing.txt")
    monkeypatch.setenv("GROQ_API_KEY", "test-only-key")
    app = AppTest.from_file(APP).run(timeout=25)
    widget(app, "text_input", "post_keyword").set_value("NO SUCH ROLE XYZ").run(timeout=25)
    assert not app.exception
    assert any("No roles match" in x.value for x in app.info)
    assert not app.chat_input[0].disabled
    assert app.session_state.chat_messages == []


def test_us_counts_do_not_use_all_location_totals():
    store = DataStore()
    frame = employer_frame(store)
    posts = store.posts
    assert frame.us_posts.sum() == len(posts)
    assert frame.set_index("board").us_posts.to_dict() == posts.groupby("board").size().to_dict()


def test_explorer_changes_and_refresh_do_not_call_or_reset_agent(monkeypatch, tmp_path):
    monkeypatch.setattr("agent_demo.groq_agent.API_KEY_FILE", tmp_path / "missing.txt")
    monkeypatch.setenv("GROQ_API_KEY", "test-only-key")
    client = mock_agent_client()
    monkeypatch.setattr(GroqAgent, "from_config", classmethod(lambda cls: cls(client)))
    app = AppTest.from_file(APP).run(timeout=25)
    widget(app, "selectbox", "focus_board").set_value("affirm").run(timeout=25)
    widget(app, "text_input", "post_keyword").set_value("engineer").run(timeout=25)
    assert client.chat.completions.create.call_count == 0
    # Explicitly ask about a different employer: the dashboard selection must not leak into the prompt.
    app.chat_input[0].set_value("Show Airbnb's filing history.").run(timeout=25)
    assert not app.exception
    assert app.session_state.focus_board == "affirm"
    assert app.session_state.post_keyword == "engineer"
    assert client.chat.completions.create.call_count == 2
    first_messages = client.chat.completions.create.call_args_list[0].kwargs["messages"]
    assert first_messages[-1] == {"role": "user", "content": "Show Airbnb's filing history."}
    history = deepcopy(app.session_state.agent_history)
    agent = app.session_state.groq_agent
    research_tools = app.session_state.dashboard_tools
    widget(app, "button", "refresh_dashboard").click().run(timeout=25)
    assert not app.exception
    assert app.session_state.dashboard_tools is not research_tools
    assert app.session_state.groq_agent is agent
    assert app.session_state.agent_history == history
    widget(app, "radio", "research_view").set_value("Forecast").run(timeout=25)
    assert not app.exception
    assert app.session_state.agent_history == history
    assert client.chat.completions.create.call_count == 2
    research_tools = app.session_state.dashboard_tools
    widget(app, "button", "clear_chat").click().run(timeout=25)
    assert app.session_state.research_view == "Forecast"
    assert app.session_state.dashboard_tools is research_tools
    assert app.session_state.agent_history == []
    assert client.chat.completions.create.call_count == 2


def test_research_failure_does_not_disable_assistant(monkeypatch, tmp_path):
    import agent_demo.dashboard as dashboard
    monkeypatch.setattr("agent_demo.groq_agent.API_KEY_FILE", tmp_path / "missing.txt")
    monkeypatch.setenv("GROQ_API_KEY", "test-only-key")
    def fail(*args):
        raise DataAccessError("Test snapshot is unavailable")
    monkeypatch.setattr(dashboard, "render_workspace", fail)
    app = AppTest.from_file(APP).run(timeout=25)
    assert not app.exception
    assert any("Research data could not be loaded" in item.value for item in app.error)
    assert not app.chat_input[0].disabled
