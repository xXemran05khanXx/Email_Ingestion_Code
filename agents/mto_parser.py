"""MTO order agent: extracts order, line-item and customer details from the email subject and body via the LLM."""

import json
import logging
import re

from agents.llm import complete, LLMUnavailableError
from agents.mts_parser import ITEM_KEYS

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You extract details from a made-to-order (MTO) vendor order email.
Return ONLY a JSON object:
{"order_id": str|null, "customer_name": str|null, "customer_address": str|null, "customer_phone": str|null,
 "items": [{"product_name": str, "color": str|null, "size": str|null, "sku": str|null, "quince_sku": str|null,
            "quantity": int, "unit_cost": number}]}
One item per product line. Rules:
- order_id: the order number from the subject.
- product_name: the product title without the trailing "- <color> / <size>" part; write " - " inside the title
  as "-" (e.g. "14K Gold Lab Grown Diamond Tennis Necklace - 5ctw - Yellow Gold / 16\\"" -> "14K Gold Lab Grown Diamond Tennis Necklace-5ctw").
- color and size: from that trailing part (color "Yellow Gold", size "16\\"").
- sku: the "Vendor SKU" value, "NA" when it is N/A or missing. quince_sku: the "SKU" value.
- quantity and unit_cost from "Cost: <qty> X $<unit>"; unit_cost is a number without the currency symbol.
- customer_address exactly as written. Use null for anything missing. Never invent values."""


def parse_order(response: str) -> dict:
    """Parse and validate the LLM JSON; total_cost is computed here, never trusted from the model."""
    response = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.strip(), flags=re.IGNORECASE)
    data = json.loads(response)
    items = data["items"]
    if not isinstance(items, list) or not items:
        raise ValueError("No items in response")
    for i in items:
        if isinstance(i["quantity"], bool) or isinstance(i["unit_cost"], bool):
            raise ValueError("Invalid number")
        i["total_cost"] = round(float(i["quantity"]) * float(i["unit_cost"]), 2)
    items = [{k: i.get(k) for k in ITEM_KEYS} for i in items]  # same item keys as MTS, missing -> null
    keys = ("order_id", "customer_name", "customer_address", "customer_phone")
    return {**{k: data.get(k) for k in keys}, "items": items}


def run_mto_parser(subject: str, body: str) -> dict:
    """Extract MTO order details. Result always includes "attempts" (LLM usage records)."""
    attempts = []
    try:
        response, attempts = complete(
            user=f"Subject: {subject}\n\n{body}", system=SYSTEM_PROMPT, max_tokens=2048
        )
        order = parse_order(response)
        logger.info("MTO order parsed: %d line items", len(order["items"]))
        return {"status": "success", "order": order, "attempts": attempts}

    except LLMUnavailableError as exc:
        logger.error("All LLM providers failed.")
        return {"status": "llm_failed", "order": None, "attempts": exc.attempts,
                "error": "All configured LLM providers failed."}

    except (ValueError, TypeError, KeyError, AttributeError, json.JSONDecodeError) as exc:
        logger.warning("Invalid MTO parse: %s", type(exc).__name__)
        return {"status": "invalid_response", "order": None, "attempts": attempts,
                "error": "Invalid LLM MTO parse response."}
