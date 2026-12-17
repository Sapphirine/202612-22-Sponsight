"""Claude tool-calling agent. Same interface as GroqAgent (from_config / answer), same query tools.

The key is read ONLY from the ANTHROPIC_API_KEY environment variable (never from a file, never from the UI).
Model: ANTHROPIC_MODEL (default claude-haiku-5-5)."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from typing import Callable

import anthropic

from .groq_agent import AgentError, collect_evidence
from .tools import QueryTools, TOOL_DEFINITIONS

DEFAULT_MODEL = "claude-haiku-5-5"
from .prompt import SYSTEM_PROMPT as _BASE_PROMPT, ZH_NOTE  # noqa: E402
SYSTEM_PROMPT = _BASE_PROMPT + ZH_NOTE
from .prompt import NO_DATA_MESSAGE  # noqa: E402


def load_api_key():
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise AgentError("Set ANTHROPIC_API_KEY in the terminal that starts this app (never paste it into a file or the chat).")
    return key


def claude_tool_definitions():
    return [{"name": t["name"], "description": t["description"], "input_schema": deepcopy(t["parameters"])}
            for t in TOOL_DEFINITIONS]


def _is_turn_start(message):
    return message.get("role") == "user" and isinstance(message.get("content"), str)


def compact_history(history, max_turns=4, max_characters=40000):
    """Keep whole recent turns (a turn starts at a plain user message); never orphan tool results."""
    turns = []
    for message in history or []:
        if not isinstance(message, dict) or message.get("role") not in ("user", "assistant"):
            raise AgentError("Conversation history has an invalid message.")
        if _is_turn_start(message):
            turns.append([])
        if not turns:
            raise AgentError("Conversation history must begin with a user message.")
        turns[-1].append(deepcopy(message))
    turns = turns[-max_turns:]
    while turns and len(json.dumps(turns, ensure_ascii=False)) > max_characters:
        turns.pop(0)
    return [m for turn in turns for m in turn]


def _blocks(response):
    """Plain-dict copy of the text and tool_use blocks (thinking blocks are not kept)."""
    out = []
    for b in response.content:
        if b.type == "text":
            out.append({"type": "text", "text": b.text})
        elif b.type == "tool_use":
            out.append({"type": "tool_use", "id": b.id, "name": b.name, "input": dict(b.input or {})})
    return out


class ClaudeAgent:
    def __init__(self, client, tools=None, model=DEFAULT_MODEL, max_tool_rounds=3):
        if type(max_tool_rounds) is not int or not 1 <= max_tool_rounds <= 5:
            raise ValueError("max_tool_rounds must be an integer from 1 to 5.")
        self.client, self.model, self.max_tool_rounds = client, model, max_tool_rounds
        self.tools = tools if tools is not None else QueryTools()

    @classmethod
    def from_config(cls, **kwargs):
        return cls.from_key(load_api_key(), **kwargs)

    @classmethod
    def from_key(cls, key, **kwargs):
        if not isinstance(key, str) or not key.strip():
            raise AgentError("Enter a valid Anthropic API key.")
        client = anthropic.Anthropic(api_key=key.strip(), timeout=60.0, max_retries=2)
        return cls(client=client, model=os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL, **kwargs)

    def _request(self, messages, system, force_tool=False):
        choice = {"type": "any" if force_tool else "auto", "disable_parallel_tool_use": True}
        kw = dict(model=self.model, max_tokens=2048, system=system, messages=deepcopy(messages),
                  tools=claude_tool_definitions(), tool_choice=choice)
        try:
            try:
                return self.client.messages.create(thinking={"type": "disabled"}, **kw)
            except anthropic.BadRequestError as exc:
                if "thinking" not in str(exc).lower():
                    raise
                return self.client.messages.create(**kw)
        except anthropic.AuthenticationError:
            raise AgentError("Anthropic rejected the API key. Check ANTHROPIC_API_KEY.") from None
        except anthropic.PermissionDeniedError:
            raise AgentError("This Anthropic account cannot use the selected model.") from None
        except anthropic.RateLimitError:
            raise AgentError("Anthropic rate limit reached. Wait a moment and retry.") from None
        except (anthropic.APITimeoutError, anthropic.APIConnectionError):
            raise AgentError("The Anthropic request timed out or could not connect. Check your network and retry.") from None
        except anthropic.BadRequestError as exc:
            if "credit balance" in str(exc).lower():
                raise AgentError("Anthropic credit balance is too low. Add credits in the Console (Plans & Billing).") from None
            raise AgentError("Anthropic rejected the request. Check the model name and retry.") from None
        except anthropic.APIStatusError:
            raise AgentError("Anthropic is temporarily unavailable. Retry in a moment.") from None

    def answer(self, question: str, history=None, on_tool: Callable | None = None):
        if not isinstance(question, str) or not question.strip() or len(question) > 4000:
            raise AgentError("Enter a question from 1 to 4,000 characters.")
        messages = [*compact_history(history), {"role": "user", "content": question.strip()}]
        trace, grounding_retry, round_number = [], False, 0
        while round_number <= self.max_tool_rounds:
            final = round_number == self.max_tool_rounds
            system = SYSTEM_PROMPT
            if final:
                system += ("\nNo tool rounds remain. Summarize the available evidence and identify missing evidence. "
                           "Do not request tools.")
            elif grounding_retry and not trace:
                system += ("\nBefore answering, call a relevant data tool. For a greeting, query the gap summary to describe "
                           "coverage. For an unrelated question, explain the supported scope after consulting that summary.")
            response = self._request(messages, system, force_tool=not trace and not final)
            if response.stop_reason == "max_tokens":
                raise AgentError("The model reached its output limit. Try a narrower question.")
            blocks = _blocks(response)
            calls = [b for b in blocks if b["type"] == "tool_use"]
            text = "".join(b["text"] for b in blocks if b["type"] == "text").strip()
            if not calls:
                if not text:
                    raise AgentError("The model returned an empty answer. Please retry.")
                if not trace and not grounding_retry:
                    grounding_retry = True
                    continue
                if not trace:
                    raise AgentError(NO_DATA_MESSAGE)
                history_out = [*messages, {"role": "assistant", "content": [{"type": "text", "text": text}]}]
                return {"answer": text, "history": history_out, "trace": trace,
                        "evidence": collect_evidence(trace), "model": self.model}
            if final:
                raise AgentError("The model exceeded the tool-call limit. Try a more specific question.")
            if len(calls) > 6 or len({c["id"] for c in calls}) != len(calls):
                raise AgentError("The model returned invalid tool calls. Please retry.")
            messages.append({"role": "assistant", "content": blocks})
            results = []
            for call in calls:
                if on_tool:
                    on_tool(call["name"])
                result = self.tools.dispatch(call["name"], call["input"])
                trace.append({"tool": call["name"], "arguments": json.dumps(call["input"], ensure_ascii=False), "result": result})
                results.append({"type": "tool_result", "tool_use_id": call["id"],
                                "content": json.dumps(result, ensure_ascii=False, allow_nan=False)})
            messages.append({"role": "user", "content": results})
            round_number += 1
        raise AgentError("The model could not complete the request.")
