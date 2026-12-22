"""MTS order agent: reads an order attachment (xlsx/csv) and extracts line items via the LLM."""

import csv
import io
import json
import logging
import re

from agents.llm import complete, LLMUnavailableError

logger = logging.getLogger(__name__)

# Per-line output is large (many fields x many SKUs), so the default 1024 is too small.
MAX_TOKENS = 8192

SYSTEM_PROMPT = """You extract line items from an MTS (made-to-stock) purchase order spreadsheet.
Return ONLY a JSON object: {"items": [ ... ]}, one entry per SKU row, with exactly these keys:
product_id, product_name, gender, color, size, sku, quantity, exit_factory_date,
unit_cost, total_cost, shipping_cost_usd, material_cost_usd, crafting_cost_usd,
factory_oh_profit_usd, product_packaging_usd, hardware_usd.
Rules: numbers as JSON numbers (no currency symbols), exit_factory_date as YYYY-MM-DD,
use null for any value that is missing. Never invent values. Skip header, total and blank rows.
The per-unit cost breakdown columns may be labelled differently; map them by meaning."""

FIELDS = [
    "product_id", "product_name", "gender", "color", "size", "sku", "quantity",
    "exit_factory_date", "unit_cost", "total_cost", "shipping_cost_usd",
    "material_cost_usd", "crafting_cost_usd", "factory_oh_profit_usd",
    "product_packaging_usd", "hardware_usd",
]
# Shared item schema stored in open_orders for both MTS and MTO; quince_sku is only filled by MTO.
ITEM_KEYS = FIELDS + ["quince_sku"]


SUPPORTED_EXTENSIONS = (".xlsx", ".csv")


def attachment_to_text(data: bytes, filename: str) -> str:
    """Flatten a spreadsheet to tab-separated text. shortcut: xlsx/csv only, PDF/images not supported yet."""
    name = filename.lower()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets:
            out.append(f"## Sheet: {ws.title}")
            for row in ws.iter_rows(values_only=True):
                if any(c is not None for c in row):
                    out.append("\t".join("" if c is None else str(c) for c in row))
        return "\n".join(out)
    if name.endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        return "\n".join("\t".join(r) for r in csv.reader(io.StringIO(text)))
    raise ValueError(f"Unsupported attachment type: {filename}")


def parse_items(response: str) -> list[dict]:
    """Parse and validate the LLM JSON; keeps only the known keys."""
    response = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.strip(), flags=re.IGNORECASE)
    items = json.loads(response).get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("No items in response")
    return [{k: i.get(k) for k in ITEM_KEYS} for i in items if isinstance(i, dict)]


def run_mts_parser(data: bytes, filename: str) -> dict:
    """Extract MTS order lines. Result always includes "attempts" (LLM usage records)."""
    attempts = []
    try:
        text = attachment_to_text(data, filename)
        response, attempts = complete(user=text, system=SYSTEM_PROMPT, max_tokens=MAX_TOKENS)
        items = parse_items(response)
        logger.info("MTS order parsed: %d line items", len(items))
        return {"status": "success", "items": items, "attempts": attempts}

    except LLMUnavailableError as exc:
        logger.error("All LLM providers failed.")
        return {"status": "llm_failed", "items": None, "attempts": exc.attempts,
                "error": "All configured LLM providers failed."}

    except (ValueError, json.JSONDecodeError, AttributeError) as exc:
        logger.warning("Invalid MTS parse: %s", type(exc).__name__)
        return {"status": "invalid_response", "items": None, "attempts": attempts,
                "error": "Invalid LLM MTS parse response."}


if __name__ == "__main__":
    import sys
    with open(sys.argv[1], "rb") as f:
        print(json.dumps(run_mts_parser(f.read(), sys.argv[1]), indent=2, default=str))
