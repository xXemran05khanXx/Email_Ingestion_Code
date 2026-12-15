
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
    """Raised when all configured LLM models fail."""


# --------------------------------------------------
# Single Model Execution
# --------------------------------------------------

def _call_model(
    model: str,
    user: str,
    system: str,
    max_tokens: int,
) -> str:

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

    content = response.choices[0].message.content or ""

    if not content.strip():
        raise ValueError("Empty response from LLM")

    return content


# --------------------------------------------------
# Primary + Fallback Execution
# --------------------------------------------------

def complete(
    user: str,
    system: str = "",
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> str:

    models = [
        ("primary", PRIMARY_MODEL),
        ("fallback", FALLBACK_MODEL),
    ]

    for provider, model in models:

        if not model:
            continue

        start_time = time.monotonic()

        try:

            logger.info(
                "Calling %s model: %s",
                provider,
                model,
            )

            result = _call_model(
                model=model,
                user=user,
                system=system,
                max_tokens=max_tokens,
            )

            duration = time.monotonic() - start_time

            logger.info(
                "%s model completed successfully in %.2f seconds",
                provider,
                duration,
            )

            return result

        except Exception as exc:

            duration = time.monotonic() - start_time

            logger.warning(
                "%s model failed: %s (%.2f seconds)",
                provider,
                type(exc).__name__,
                duration,
            )

            continue

    logger.error("All configured LLM models failed.")

    raise LLMUnavailableError(
        "All configured LLM models failed."
    )
