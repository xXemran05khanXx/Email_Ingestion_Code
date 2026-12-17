
"""Email agent: builds the prompt and calls the LLM."""

import json
import logging
import re

from agents.llm import complete, LLMUnavailableError
from agents.prompt import SYSTEM_PROMPT, build_user_prompt


logger = logging.getLogger(__name__)

ALLOWED_LABELS = {
    "PO-MTO",
    "PO-MTS",
    "Review Required",
    "Other",
}


def parse_response(response: str) -> dict:
    """Parse and validate the LLM classification response."""

    response = response.strip()

    response = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        response,
        flags=re.IGNORECASE,
    )

    result = json.loads(response)

    if not isinstance(result, dict):
        raise ValueError("Response must be a JSON object")

    label = result.get("label")
    confidence = result.get("confidence")
    reason = result.get("reason")

    if label not in ALLOWED_LABELS:
        raise ValueError("Invalid classification label")

    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not 0 <= confidence <= 1
    ):
        raise ValueError("Invalid confidence value")

    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Invalid classification reason")

    return {
        "label": label,
        "confidence": float(confidence),
        "reason": reason.strip(),
    }


def run_agent(
    subject: str,
    sender: str,
    body: str,
    attachments: list[str] | None = None,
) -> dict:
    """Classify an email using the configured LLM. Result always includes "attempts" (LLM usage records)."""

    attempts = []

    try:
        user_prompt = build_user_prompt(
            subject,
            sender,
            body,
            attachments,
        )

        response, attempts = complete(
            user=user_prompt,
            system=SYSTEM_PROMPT,
        )

        result = parse_response(response)

        logger.info(
            "Email classified: %s (confidence: %.2f)",
            result["label"],
            result["confidence"],
        )

        return {
            "status": "success",
            "classification": result,
            "attempts": attempts,
        }

    except LLMUnavailableError as exc:
        logger.error("All LLM providers failed.")

        return {
            "status": "llm_failed",
            "classification": None,
            "attempts": exc.attempts,
            "error": "All configured LLM providers failed.",
        }

    except (ValueError, json.JSONDecodeError) as exc:
        logger.warning(
            "Invalid classification response: %s",
            type(exc).__name__,
        )

        return {
            "status": "invalid_response",
            "classification": None,
            "attempts": attempts,
            "error": "Invalid LLM classification response.",
        }


if __name__ == "__main__":

    result = run_agent(
        subject="New Purchase Order",
        sender="orders@quince.com",
        body="We have a new purchase order PO 95375 containing 130 units for 17 SKUs.",
    )

    print(json.dumps(result, indent=4))
