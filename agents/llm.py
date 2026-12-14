"""Thin wrapper around the Anthropic client."""
import os

from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
_client = Anthropic()  # reads ANTHROPIC_API_KEY


def complete(user: str, system: str = "", max_tokens: int = 1024) -> str:
    response = _client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(b.text for b in response.content if b.type == "text")
