import json
import os
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from claimpro.api import create_app
from claimpro.llm import DraftError
from claimpro.models import Claim, DocType, Document, IncidentInput
from claimpro.repository import Repository
from claimpro.rules import RuleRegistry

TODAY = date(2026, 11, 29)  # fixed clock so deadline tests never drift


# ---------- traceability capture (used by tools/trace.py) ----------
_RESULTS: dict[str, dict] = {}


def pytest_runtest_logreport(report):
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        _RESULTS.setdefault(report.nodeid, {})["outcome"] = report.outcome


def pytest_collection_modifyitems(items):
    for item in items:
        ids = [i for m in item.iter_markers("req") for i in m.args]
        _RESULTS.setdefault(item.nodeid, {})["reqs"] = ids
        doc = (item.function.__doc__ or "").strip().splitlines()
        _RESULTS[item.nodeid]["doc"] = doc[0] if doc else ""


def pytest_sessionfinish(session):
    out = os.environ.get("TRACE_OUT")
    if out:
        with open(out, "w") as f:
            json.dump(_RESULTS, f, indent=2)


# ---------- fixtures ----------
@pytest.fixture
def rules():
    return RuleRegistry()


def incident(**over) -> IncidentInput:
    base = dict(
        shipment_ref="BOL-48213", carrier_id="gulfstream-ltl", mode="LTL", claim_type="damage",
        delivery_date=date(2026, 11, 2), client="Sunbird Home Goods",
        items=[{"sku": "LAMP-220", "description": "Ceramic table lamp", "quantity_affected": 6,
                "unit_cost": "84.50", "unit_weight_lb": "9"}],
        freight_charge="142.00", salvage_value="0", notes="Pallet crushed; exception on POD.",
    )
    base.update(over)
    return IncidentInput.model_validate(base)


@pytest.fixture
def make_claim():
    def _make(docs=(DocType.BOL, DocType.POD, DocType.INVOICE, DocType.PHOTOS), **over):
        c = Claim(incident=incident(**over))
        c.documents = [Document(doc_type=d, filename=f"{d.value}.pdf") for d in docs]
        return c
    return _make


class EchoLLM:
    """A well-behaved fake model: returns the template letter, as a good model would."""
    name = "llm"

    def __init__(self):
        self.calls = 0
        self.prompts = []

    def complete(self, system, prompt):
        from claimpro.llm import template_letter
        self.calls += 1
        self.prompts.append(prompt)
        facts = json.loads(prompt.split("\n", 1)[1])
        return "Dear Claims Team,\n" + template_letter(facts)


class HallucinatingLLM:
    """Invents a bigger number and an unattached document."""
    name = "llm"

    def __init__(self):
        self.calls = 0

    def complete(self, system, prompt):
        self.calls += 1
        return "Claim for BOL-48213, SKU LAMP-220. We claim $9,999.00. Enclosed: inspection report."


class DownLLM:
    name = "llm"

    def __init__(self):
        self.calls = 0

    def complete(self, system, prompt):
        self.calls += 1
        raise DraftError("503 service unavailable")


@pytest.fixture
def api_factory():
    def _make(client=None):
        repo = Repository()
        app = create_app(repo=repo, rules=RuleRegistry(), client=client, clock=lambda: TODAY)
        return TestClient(app), repo
    return _make


SPEC = {"X-User": "maria", "X-Role": "Specialist"}
MGR = {"X-User": "dev", "X-Role": "Manager"}
ASSOC = {"X-User": "joe", "X-Role": "Associate"}


def incident_json(**over):
    return json.loads(incident(**over).model_dump_json())


def money(s):
    return Decimal(s)
