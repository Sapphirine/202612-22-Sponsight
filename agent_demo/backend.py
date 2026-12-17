"""Pick the chat backend: Claude when ANTHROPIC_API_KEY is set, otherwise the original Groq agent."""
import os

from .groq_agent import AgentError, GroqAgent, load_api_key as load_groq_key
from .claude_agent import ClaudeAgent, DEFAULT_MODEL as CLAUDE_MODEL, load_api_key as load_claude_key


def use_claude():
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def load_api_key():
    return load_claude_key() if use_claude() else load_groq_key()


def make_agent():
    return ClaudeAgent.from_config() if use_claude() else GroqAgent.from_config()


def backend_label():
    return f"Claude ({os.environ.get('ANTHROPIC_MODEL', '').strip() or CLAUDE_MODEL})" if use_claude() else "Groq (gpt-oss)"
