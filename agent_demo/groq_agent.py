"""Groq tool-calling agent with a local key file or environment configuration."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import sys
from typing import Callable

from openai import (APIConnectionError, APIStatusError, APITimeoutError,
                    AuthenticationError, OpenAI, PermissionDeniedError, RateLimitError)

from .tools import QueryTools, TOOL_DEFINITIONS

BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-120b"
API_KEY_FILE = Path(__file__).resolve().with_name("apikey.txt")
from .prompt import SYSTEM_PROMPT  # noqa: E402


class AgentError(Exception):
    """A user-facing configuration, protocol or API failure (no raw API payloads)."""


def load_api_key():
    """Prefer the user's fixed file; extract credentials only, never execute its contents."""
    if API_KEY_FILE.exists():
        try:
            content = API_KEY_FILE.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            raise AgentError("Cannot read agent_demo/apikey.txt. Save it as UTF-8 and check file permissions.") from None
        # Accept a plain key or a copied curl/config snippet containing one unique key.
        keys = set(re.findall(r"\bgsk_[A-Za-z0-9]+\b", content))
        if len(keys) != 1:
            raise AgentError("agent_demo/apikey.txt must contain exactly one unique Groq API key.")
        return keys.pop()
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise AgentError("Configure agent_demo/apikey.txt or GROQ_API_KEY before starting a query.")
    return key


def chat_tool_definitions():
    """Convert our Responses-style definitions to Chat Completions format."""
    return [{"type": "function", "function": {
        "name": item["name"], "description": item["description"],
        "parameters": deepcopy(item["parameters"]),
    }} for item in TOOL_DEFINITIONS]


def compact_history(history, max_turns=4, max_characters=40000):
    """Drop complete old turns, never orphaning tool results or calls."""
    turns = []
    for message in history or []:
        if not isinstance(message, dict) or message.get("role") not in ("user", "assistant", "tool"):
            raise AgentError("Conversation history has an invalid message.")
        if message["role"] == "user":
            turns.append([])
        if not turns:
            raise AgentError("Conversation history must begin with a user message.")
        turns[-1].append(deepcopy(message))
    turns = turns[-max_turns:]
    while turns and len(json.dumps(turns, ensure_ascii=False)) > max_characters:
        turns.pop(0)
    return [message for turn in turns for message in turn]


def collect_evidence(trace):
    """Build UI evidence exclusively from executed tools, never model-generated citations."""
    posts, sources, scopes, caveats = {}, [], [], []
    for entry in trace:
        result = entry["result"]
        for key, target in (("sources", sources), ("caveats", caveats)):
            for item in result.get(key, []):
                if item not in target:
                    target.append(item)
        scope = result.get("scope")
        if scope and scope not in scopes:
            scopes.append(scope)
        data = result.get("data")
        if not isinstance(data, dict):
            continue
        records = list(data.get("posts", []))
        records += [item["example"] for item in data.get("employers", []) if "example" in item]
        for post in records:
            if isinstance(post, dict) and post.get("id"):
                posts[(post.get("board"), post["id"])] = deepcopy(post)
    return {"posts": list(posts.values()), "sources": sources, "scopes": scopes, "caveats": caveats}


class GroqAgent:
    def __init__(self, client, tools=None, model=DEFAULT_MODEL, max_tool_rounds=3):
        if type(max_tool_rounds) is not int or not 1 <= max_tool_rounds <= 5:
            raise ValueError("max_tool_rounds must be an integer from 1 to 5.")
        self.client = client
        self.tools = tools if tools is not None else QueryTools()
        self.model = model
        self.max_tool_rounds = max_tool_rounds

    @classmethod
    def from_config(cls, **kwargs):
        return cls.from_key(load_api_key(), **kwargs)

    @classmethod
    def from_env(cls, **kwargs):
        key = os.environ.get("GROQ_API_KEY", "").strip()
        if not key:
            raise AgentError("GROQ_API_KEY is missing. Set it in the terminal that starts this app.")
        return cls.from_key(key, **kwargs)

    @classmethod
    def from_key(cls, key, **kwargs):
        """Create a client without copying its credential into messages or files."""
        if not isinstance(key, str) or not key.strip():
            raise AgentError("Enter a valid Groq API key.")
        key = key.strip()
        client = OpenAI(api_key=key, base_url=BASE_URL, timeout=30.0, max_retries=0)
        return cls(client=client, model=os.environ.get("GROQ_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL, **kwargs)

    def _request(self, messages, *, final=False):
        try:
            response = self.client.chat.completions.create(
                model=self.model, messages=deepcopy(messages), tools=chat_tool_definitions(),
                tool_choice="none" if final else "auto", parallel_tool_calls=False,
                max_completion_tokens=4096,
            )
        except AuthenticationError:
            raise AgentError("Groq rejected the API key. Update agent_demo/apikey.txt or GROQ_API_KEY.") from None
        except PermissionDeniedError:
            raise AgentError("This Groq account cannot access the selected model. Check model permissions.") from None
        except RateLimitError:
            raise AgentError("Groq rate limit reached. Wait before retrying or check your account limits.") from None
        except (APITimeoutError, APIConnectionError):
            raise AgentError("The Groq request timed out or could not connect. Check your network and retry.") from None
        except APIStatusError:
            raise AgentError("Groq rejected the request or is temporarily unavailable. Check model availability and retry.") from None
        if not response.choices:
            raise AgentError("Groq returned no response choices. Please retry.")
        choice = response.choices[0]
        if choice.finish_reason == "length":
            raise AgentError("The model reached its output limit. Try a narrower question.")
        return choice.message

    def answer(self, question: str, history=None, on_tool: Callable | None = None):
        if not isinstance(question, str) or not question.strip() or len(question) > 4000:
            raise AgentError("Enter a question from 1 to 4,000 characters.")
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    *compact_history(history), {"role": "user", "content": question.strip()}]
        trace = []
        # If the model initially answers without querying, give it one grounded-answer retry.
        grounding_retry = False
        round_number = 0
        while round_number <= self.max_tool_rounds:
            final = round_number == self.max_tool_rounds
            request_messages = messages
            if final:
                request_messages = messages + [{"role": "system", "content":
                    "No tool rounds remain. Summarize the available evidence; identify missing evidence. Do not request tools."}]
            message = self._request(request_messages, final=final)
            calls = message.tool_calls or []
            if not calls:
                content = message.content or ""
                if not content.strip():
                    raise AgentError("The model returned an empty answer. Please retry.")
                # Dataset questions always get a fresh query; greetings need no exceptions/heuristics.
                if not trace and not grounding_retry:
                    grounding_retry = True
                    messages.append({"role": "system", "content":
                        "Before answering, call a relevant data tool. For a greeting, query the gap summary to describe coverage. "
                        "For an unrelated question, explain the supported scope after consulting that summary."})
                    continue
                if not trace:
                    raise AgentError("The model did not query the dataset. Try a specific employer or analysis question.")
                # Do not retain the temporary grounding instruction in user conversation history.
                history_out = [deepcopy(item) for item in messages if item["role"] != "system"]
                history_out.append({"role": "assistant", "content": content})
                return {"answer": content, "history": history_out, "trace": trace,
                        "evidence": collect_evidence(trace), "model": self.model}
            if final:
                raise AgentError("The model exceeded the tool-call limit. Try a more specific question.")
            if len(calls) > 6:
                raise AgentError("The model requested too many tools at once. Try a narrower question.")
            if any(not call.id or call.type != "function" for call in calls) or len({c.id for c in calls}) != len(calls):
                raise AgentError("The model returned invalid tool-call identifiers. Please retry.")
            messages.append({"role": "assistant", "content": message.content,
                             "tool_calls": [{"id": c.id, "type": "function", "function": {
                                 "name": c.function.name, "arguments": c.function.arguments}} for c in calls]})
            for call in calls:
                if on_tool:
                    on_tool(call.function.name)
                result = self.tools.dispatch(call.function.name, call.function.arguments)
                trace.append({"tool": call.function.name, "arguments": call.function.arguments, "result": result})
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": json.dumps(result, ensure_ascii=False, allow_nan=False)})
            round_number += 1
        raise AgentError("The model could not complete the request.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", default="What does the dataset show about Airbnb sponsorship? Provide job-post evidence.")
    args = parser.parse_args()
    # Python's SDK decodes API JSON as UTF-8; avoid Windows console mojibake.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = GroqAgent.from_config().answer(args.question)
    except AgentError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(result["answer"])
    print("\nExecuted tools:", ", ".join(item["tool"] for item in result["trace"]))
    print("\nEvidence:")
    print(json.dumps(result["evidence"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
