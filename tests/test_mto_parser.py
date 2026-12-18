"""Offline check of the MTO parser with a mocked LLM. Run: python tests/test_mto_parser.py (from project root)."""
import json
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.getcwd())
from agents import mto_parser

reply = "```json\n" + json.dumps({
    "order_id": "48328564", "customer_name": "Carter Obrien",
    "customer_address": "Cole Obroi, Evergreen, Colorado, United States, 80039",
    "customer_phone": "+1602732938",
    "items": [{"product_name": "14K Gold Lab Grown Diamond Tennis Necklace-5ctw", "color": "Yellow Gold",
               "size": "16\"", "sku": "NA", "quince_sku": "LB145190", "quantity": 2, "unit_cost": 1732.44}],
}) + "\n```"
with patch.object(mto_parser, "complete", return_value=(reply, [])):
    r = mto_parser.run_mto_parser("Quince | new order 48328564", "body")
assert r["status"] == "success" and r["order"]["items"][0]["total_cost"] == 3464.88
with patch.object(mto_parser, "complete", return_value=("not json", [])):
    assert mto_parser.run_mto_parser("s", "b")["status"] == "invalid_response"
print("mto parser checks passed")
