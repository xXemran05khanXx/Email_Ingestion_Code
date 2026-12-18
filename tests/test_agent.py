"""Offline check of run_agent with a mocked LLM. Run: python tests/test_agent.py (from project root)."""
import json
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.getcwd())
from agents import agent

reply = json.dumps({"label": "PO-MTS", "confidence": 0.95, "reason": "purchase order"})
with patch.object(agent, "complete", return_value=(reply, [])):
    result = agent.run_agent(
        subject="New Purchase Order",
        sender="orders@quince.com",
        body="We have a new purchase order PO 95375 containing 130 units for 17 SKUs.",
    )

assert result["status"] == "success" and result["classification"]["label"] == "PO-MTS"
print("agent check passed")
