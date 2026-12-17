
"""
LLM manager with automatic fallback support.
"""

import logging
import os
import time

# --- Anthropic (disabled for testing; using Gemini via litellm) ---
# from anthropic import Anthropic
# from anthropic import APIError, APITimeoutError
import litellm
from dotenv import load_dotenv


# --------------------------------------------------
# Configuration
# --------------------------------------------------

load_dotenv()

logger = logging.getLogger(__name__)

PRIMARY_MODEL = os.getenv(
    "PRIMARY_LLM_MODEL",
    "gemini/gemini-3.5-flash-lite",  # litellm reads GEMINI_API_KEY from env
    # "claude-sonnet-4-5",
)

FALLBACK_MODEL = os.getenv(
    "FALLBACK_LLM_MODEL",
    "gemini/gemini-3.5-flash",
    # "claude-haiku-4-5",
)

DEFAULT_MAX_TOKENS = int(
    os.getenv("LLM_MAX_TOKENS", "1024")
)

LLM_TIMEOUT = int(
    os.getenv("LLM_TIMEOUT", "30")
)


# --------------------------------------------------
# Anthropic Client (disabled for testing)
# --------------------------------------------------

# _client = Anthropic(
#     api_key=os.getenv("ANTHROPIC_API_KEY"),
#     timeout=LLM_TIMEOUT,
#     max_retries=0,
# )


# --------------------------------------------------
# Exceptions
# --------------------------------------------------

class LLMUnavailableError(Exception):
    """Raised when all configured LLM models fail; .attempts holds the per-call usage records."""

    def __init__(self, message, attempts=None):
        super().__init__(message)
        self.attempts = attempts or []


# --------------------------------------------------
# Single Model Execution
# --------------------------------------------------

def _call_model(
    model: str,
    user: str,
    system: str,
    max_tokens: int,
):

    # --- Anthropic version (disabled) ---
    # response = _client.messages.create(
    #     model=model,
    #     max_tokens=max_tokens,
    #     system=system,
    #     messages=[{"role": "user", "content": user}],
    # )
    # content = "".join(
    #     block.text for block in response.content if block.type == "text"
    # )

    # --- Gemini via litellm ---
    response = litellm.completion(
        model=model,
        max_tokens=max_tokens,
        timeout=LLM_TIMEOUT,
        num_retries=0,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )

    return response


def _usage(response):
    """Token counts from provider metadata; None (never 0) when missing."""
    u = getattr(response, "usage", None)
    inp = getattr(u, "prompt_tokens", None)
    out = getattr(u, "completion_tokens", None)
    total = getattr(u, "total_tokens", None)
    if total is None and inp is not None and out is not None:
        total = inp + out
    return {"input_tokens": inp, "output_tokens": out, "total_tokens": total}


def _estimate_cost(response):
    """Kept apart from token collection: cost is only an estimate and may be unavailable."""
    try:
        return litellm.completion_cost(completion_response=response)
    except Exception:
        return None


def _split_model(model):
    # shortcut: assumes litellm's "provider/model" naming, unprefixed names get provider "unknown".
    provider, _, name = model.partition("/")
    return (provider, name) if name else ("unknown", model)


# --------------------------------------------------
# Primary + Fallback Execution
# --------------------------------------------------

def complete(
    user: str,
    system: str = "",
    max_tokens: int = DEFAULT_MAX_TOKENS,
):
    """Return (text, attempts). attempts has one usage record per model call."""

    models = [
        ("primary", PRIMARY_MODEL),
        ("fallback", FALLBACK_MODEL),
    ]
    attempts = []

    for provider, model in models:

        if not model:
            continue

        start_time = time.monotonic()
        usage = {"input_tokens": None, "output_tokens": None, "total_tokens": None}
        cost = None
        error_type = None

        try:

            logger.info(
                "Calling %s model: %s",
                provider,
                model,
            )

            response = _call_model(
                model=model,
                user=user,
                system=system,
                max_tokens=max_tokens,
            )

            # Tokens are billed even if the text turns out empty, so record them first.
            usage = _usage(response)
            cost = _estimate_cost(response)

            result = response.choices[0].message.content or ""

            if not result.strip():
                raise ValueError("Empty response from LLM")

        except Exception as exc:
            error_type = type(exc).__name__

        duration = time.monotonic() - start_time
        llm_provider, llm_model = _split_model(model)
        attempts.append({
            "llm_provider": llm_provider,
            "llm_model": llm_model,
            "attempt": len(attempts) + 1,
            "success": error_type is None,
            **usage,
            "response_time_ms": int(duration * 1000),
            "estimated_cost": cost,
            "error_type": error_type,
        })

        if error_type is None:
            logger.info(
                "%s model completed successfully in %.2f seconds",
                provider,
                duration,
            )
            return result, attempts

        logger.warning(
            "%s model failed: %s (%.2f seconds)",
            provider,
            error_type,
            duration,
        )

    logger.error("All configured LLM models failed.")

    raise LLMUnavailableError(
        "All configured LLM models failed.",
        attempts,
    )
