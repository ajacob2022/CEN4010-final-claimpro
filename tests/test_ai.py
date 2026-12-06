"""AI drafting, guardrails and the runtime agent pipeline (FR-07, FR-08, NFR-02, NFR-03)."""
import json

import pytest

from claimpro.agents import Orchestrator
from claimpro.guardrails import check_draft
from claimpro.llm import claim_facts, redact, template_letter
from claimpro.models import DocType, Status
from claimpro.services import build_checklist, value_claim
from conftest import TODAY, DownLLM, EchoLLM, HallucinatingLLM


def prepared(make_claim, rules, **over):
    c = make_claim(**over)
    pack = rules.get(c.incident.carrier_id)
    c.checklist = build_checklist(c, pack)
    c.valuation = value_claim(c, pack)
    return c, pack


def run(rules, claim, client):
    log = []
    res = Orchestrator(rules, client).run(claim, lambda a, act, d: log.append((a, act, d)), today=TODAY)
    return res, log


# ---------- FR-08 guardrails ----------
@pytest.mark.req("FR-08")
def test_template_letter_passes_guardrails(make_claim, rules):
    """The deterministic template always passes its own checks."""
    c, pack = prepared(make_claim, rules)
    assert check_draft(template_letter(claim_facts(c, pack)), c) == []


@pytest.mark.req("FR-08")
def test_guardrail_catches_invented_amount_and_document(make_claim, rules):
    """A draft with $9,999.00 and an unattached inspection report fails twice."""
    c, _ = prepared(make_claim, rules)
    issues = check_draft("BOL-48213 LAMP-220 $649.00 $9,999.00 see inspection report", c)
    assert "unexpected amount 9999.00" in issues
    assert any("Inspection report" in i for i in issues)


@pytest.mark.req("FR-08")
def test_guardrail_requires_reference_sku_and_amount(make_claim, rules):
    """A vague draft is flagged for missing amount, reference and SKU."""
    c, _ = prepared(make_claim, rules)
    issues = check_draft("Please pay us for the broken lamps.", c)
    assert {"claimed amount 649.00 missing", "shipment reference missing", "SKU LAMP-220 missing"} <= set(issues)


# ---------- FR-07 / NFR-02 drafting and fallback ----------
@pytest.mark.req("FR-07")
def test_good_llm_draft_is_used(make_claim, rules):
    """A model draft that passes guardrails is kept with source 'llm'."""
    llm = EchoLLM()
    res, _ = run(rules, make_claim(), llm)
    assert res.claim.draft.source == "llm" and res.claim.draft.guardrail_passed and llm.calls == 1
    assert res.claim.status == Status.READY


@pytest.mark.req("FR-07", "FR-08", "NFR-02")
def test_hallucinating_llm_falls_back_to_template(make_claim, rules):
    """Two rejected model drafts lead to the template; both rejections are logged."""
    llm = HallucinatingLLM()
    res, log = run(rules, make_claim(), llm)
    assert llm.calls == 2 and res.claim.draft.source == "template" and res.claim.draft.guardrail_passed
    assert sum(1 for _, act, _ in log if act == "llm_draft_rejected") == 2
    assert ("DraftingAgent", "template_fallback", "used deterministic template") in log


@pytest.mark.req("NFR-02")
def test_model_outage_never_blocks_claim(make_claim, rules):
    """A model that errors still yields a reviewable claim via the template."""
    res, log = run(rules, make_claim(), DownLLM())
    assert res.claim.status == Status.READY and res.claim.draft.source == "template"
    assert any(act == "llm_error" for _, act, _ in log)


@pytest.mark.req("NFR-02")
def test_no_model_configured_uses_template(make_claim, rules):
    """With no API key the pipeline runs template-only."""
    res, _ = run(rules, make_claim(), None)
    assert res.claim.draft.source == "template"


# ---------- NFR-03 data sent to the model ----------
@pytest.mark.req("NFR-03")
def test_prompt_has_no_personal_data(make_claim, rules):
    """Emails and phone numbers in notes are redacted; user names never sent."""
    llm = EchoLLM()
    c = make_claim(notes="Call Rita at 954-555-0142 or rita@sunbird.example")
    c.created_by = "maria.lopez"
    run(rules, c, llm)
    sent = llm.prompts[0]
    assert "954-555-0142" not in sent and "rita@sunbird.example" not in sent
    assert "[redacted-phone]" in sent and "maria.lopez" not in sent


@pytest.mark.req("NFR-03")
def test_redact_handles_common_formats():
    """Redaction covers +1 (954) 555-0142 and dotted emails."""
    assert "555" not in redact("+1 (954) 555-0142")
    assert redact("a.b+c@x.co") == "[redacted-email]"


# ---------- pipeline gating ----------
@pytest.mark.req("FR-04", "FR-05")
def test_pipeline_holds_incomplete_or_expired_claims(make_claim, rules):
    """Missing evidence or a passed deadline keeps the claim in Draft."""
    missing, _ = run(rules, make_claim(docs=(DocType.BOL,)), None)
    assert missing.claim.status == Status.DRAFT
    from datetime import date
    expired, log = run(rules, make_claim(delivery_date=date(2025, 1, 2)), None)
    assert expired.claim.deadline.level == "Expired" and expired.claim.status == Status.DRAFT
    assert any(act == "held_in_draft" for _, act, _ in log)


@pytest.mark.req("FR-13")
def test_every_agent_step_is_audited(make_claim, rules):
    """Each of the six agents writes a 'step' audit entry."""
    _, log = run(rules, make_claim(), None)
    agents = [a for a, act, _ in log if act == "step"]
    assert agents == ["IntakeAgent", "EvidenceAgent", "DeadlineAgent", "ValuationAgent",
                      "DraftingAgent", "GuardrailAgent"]


# ---------- real model client, with the network mocked ----------
class _Resp:
    def __init__(self, payload, status=200):
        self.payload, self.status = payload, status

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status}")

    def json(self):
        return self.payload


@pytest.mark.req("FR-07", "NFR-03")
def test_anthropic_client_request_and_parse(monkeypatch):
    """The client sends the key in a header, reads the model from env, and joins text blocks."""
    import httpx
    from claimpro.llm import AnthropicClient
    seen = {}

    def fake_post(url, headers, json, timeout):
        seen.update(url=url, headers=headers, body=json)
        return _Resp({"content": [{"type": "text", "text": "Hello "}, {"type": "text", "text": "carrier"}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setenv("CLAIMPRO_MODEL", "claude-test")
    out = AnthropicClient(api_key="sk-test").complete("sys", "prompt")
    assert out == "Hello carrier" and seen["headers"]["x-api-key"] == "sk-test"
    assert seen["body"]["model"] == "claude-test" and seen["body"]["system"] == "sys"


@pytest.mark.req("NFR-02", "NFR-03")
def test_anthropic_client_errors_become_draft_errors(monkeypatch):
    """No key, or an HTTP failure, raises DraftError so the template takes over."""
    import httpx
    from claimpro.llm import AnthropicClient, DraftError
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(DraftError):
        AnthropicClient()
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp({}, status=529))
    with pytest.raises(DraftError):
        AnthropicClient(api_key="sk-test").complete("s", "p")
