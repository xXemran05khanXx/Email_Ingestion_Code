"""Offline checks for service_logs / llm_usage_logs. Run: python tests/test_logging.py (from project root)."""
import json
import os
import sys
import types
from types import SimpleNamespace as NS

sys.path.insert(0, os.getcwd())
for mod in ("win32com", "win32com.client"):  # Outlook COM isn't needed here
    sys.modules.setdefault(mod, types.ModuleType(mod))

import litellm
from agents import llm
from helpers import pipeline

GOOD = json.dumps({"label": "PO-MTO", "confidence": 0.9, "reason": "po"})
REVIEW = json.dumps({"label": "Review Required", "confidence": 0.5, "reason": "unsure"})


def resp(text, usage=NS(prompt_tokens=10, completion_tokens=5, total_tokens=15)):
    return NS(choices=[NS(message=NS(content=text))], usage=usage)


def script(*steps):
    """Fake litellm.completion: each step is a response or an Exception."""
    it = iter(steps)

    def fake(**_):
        s = next(it)
        if isinstance(s, Exception):
            raise s
        return s
    litellm.completion = fake
    litellm.completion_cost = lambda **_: 0.001


class FakeColl:
    def __init__(self): self.docs = []
    def insert_one(self, d): self.docs.append(d)
    def insert_many(self, d): self.docs.extend(d)


class FakeRepo:
    def __init__(self): self.updates = []
    def find_pending(self, n): return [{"_id": 1, "message_id": "m1", "srn": 7, "subject": "SECRET", "body": "SECRET"}]
    def update(self, i, f): self.updates.append(f)


def run(*steps):
    script(*steps)
    from db.log_repo import LogRepo
    svc, usage = FakeColl(), FakeColl()
    pipeline.classify_pending(FakeRepo(), LogRepo(svc, usage), "exec-1")
    assert "SECRET" not in json.dumps(svc.docs + usage.docs, default=str)  # no email content logged
    return svc.docs, usage.docs


# 1/2. successful LLM classification: exact tokens, ids correlate
s, u = run(resp(GOOD))
assert s[0]["status"] == "SUCCESS" and s[0]["retry_count"] == 0 and s[0]["srn"] == 7
assert (u[0]["input_tokens"], u[0]["output_tokens"], u[0]["total_tokens"]) == (10, 5, 15)
assert u[0]["execution_id"] == s[0]["execution_id"] == "exec-1" and u[0]["message_id"] == "m1"
assert u[0]["llm_provider"] == "gemini" and u[0]["estimated_cost"] == 0.001

# 3. primary fails, fallback succeeds: two usage rows, retry_count 1
s, u = run(RuntimeError("boom api_key=XYZ"), resp(GOOD))
assert s[0]["status"] == "SUCCESS" and s[0]["retry_count"] == 1 and len(u) == 2
assert u[0]["success"] is False and u[0]["error_type"] == "RuntimeError" and u[1]["success"] is True
assert "XYZ" not in json.dumps(u, default=str)  # exception text never stored

# all models fail: FAILED, email left pending
s, u = run(RuntimeError("x"), RuntimeError("y"))
assert s[0]["status"] == "FAILED" and s[0]["error_type"] == "LLMUnavailableError" and len(u) == 2

# 5. invalid response: FAILED but the tokens were really spent, so usage is kept
s, u = run(resp("not json"))
assert s[0]["status"] == "FAILED" and s[0]["error_type"] == "InvalidLLMResponse" and u[0]["total_tokens"] == 15

# review label
s, _ = run(resp(REVIEW))
assert s[0]["status"] == "REVIEW"

# 6. missing usage metadata: null, never 0
s, u = run(resp(GOOD, usage=None))
assert s[0]["status"] == "SUCCESS" and u[0]["input_tokens"] is None and u[0]["total_tokens"] is None

# 4. MongoDB logging failure must not break processing
class Broken:
    def insert_one(self, d): raise RuntimeError("mongo down")
    insert_many = insert_one
script(resp(GOOD))
from db.log_repo import LogRepo
repo = FakeRepo()
pipeline.classify_pending(repo, LogRepo(Broken(), Broken()), "exec-1")
assert repo.updates and repo.updates[0]["processing_status"] == "classified"

print("all logging checks passed")
