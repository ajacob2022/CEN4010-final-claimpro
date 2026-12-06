"""AI drafting clients (FR-07, NFR-02, NFR-03).

The model only writes words. Numbers arrive pre-computed in the prompt and are
re-checked by guardrails.py afterwards (NFR-08)."""
from __future__ import annotations

import json
import os
import re
from typing import Protocol

from .models import DOC_LABELS, Claim
from .rules import RulePack
from .services import fmt_usd

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


class DraftError(RuntimeError):
    pass


class LLMClient(Protocol):
    name: str

    def complete(self, system: str, prompt: str) -> str: ...


def redact(text: str) -> str:
    """Strip personal contact data before anything leaves the system (NFR-03)."""
    return PHONE_RE.sub("[redacted-phone]", EMAIL_RE.sub("[redacted-email]", text))


def claim_facts(claim: Claim, pack: RulePack) -> dict:
    """The only data the model sees: no user names, no contact details."""
    inc, val = claim.incident, claim.valuation
    assert val is not None and claim.checklist is not None
    return {
        "carrier": pack.carrier_name,
        "shipment_ref": inc.shipment_ref,
        "claim_type": inc.claim_type.value,
        "delivery_date": inc.delivery_date.isoformat(),
        "client": inc.client,
        "items": [
            {"sku": i.sku, "description": i.description, "quantity": i.quantity_affected,
             "unit_cost": fmt_usd(i.unit_cost), "line_total": fmt_usd(val.line_totals[i.sku])}
            for i in inc.items
        ],
        "goods_value": fmt_usd(val.goods_value),
        "freight_included": fmt_usd(val.freight_included),
        "salvage_deducted": fmt_usd(val.salvage_deducted),
        "claimed_amount": fmt_usd(val.claimed_amount),
        "liability_capped": val.capped,
        "enclosures": [DOC_LABELS[d.doc_type] for d in claim.documents],
        "notes": redact(inc.notes),
    }


SYSTEM_PROMPT = (
    "You draft freight loss and damage claim letters for a 3PL claims specialist. "
    "Use ONLY the facts given. Copy every dollar amount exactly as given; never compute or invent numbers. "
    "Mention the shipment reference and every SKU. List as enclosures only the documents in 'enclosures'. "
    "Do not name any other documents. Plain business letter, under 300 words, no markdown."
)


def build_prompt(facts: dict) -> str:
    return "Draft the claim letter from these facts:\n" + json.dumps(facts, indent=2)


class AnthropicClient:
    """Calls the Claude Messages API when ANTHROPIC_API_KEY is set."""

    name = "llm"

    def __init__(self, api_key: str | None = None, model: str | None = None, timeout: float = 20.0):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self.model = model or os.environ.get("CLAIMPRO_MODEL", "claude-sonnet-5-5")
        self.timeout = timeout
        if not self.api_key:
            raise DraftError("ANTHROPIC_API_KEY not set")

    def complete(self, system: str, prompt: str) -> str:
        import httpx

        try:
            r = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": self.model, "max_tokens": 800, "system": system,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=self.timeout,
            )
            r.raise_for_status()
            return "".join(b.get("text", "") for b in r.json()["content"])
        except Exception as exc:  # network, auth, timeout, schema
            raise DraftError(str(exc)) from exc


def template_letter(facts: dict) -> str:
    """Deterministic fallback drafter (NFR-02). Always passes guardrails by construction."""
    lines = [
        f"To: {facts['carrier']} Claims Department",
        f"Re: Freight {facts['claim_type']} claim, shipment {facts['shipment_ref']}",
        "",
        f"Coastline Fulfillment, on behalf of {facts['client']}, files this claim for "
        f"{facts['claim_type']} to shipment {facts['shipment_ref']}, delivered or due on {facts['delivery_date']}.",
        "",
        "Affected items:",
    ]
    for it in facts["items"]:
        name = f"{it['sku']} {it['description']}".strip()
        lines.append(f"- {name}: {it['quantity']} x {it['unit_cost']} = {it['line_total']}")
    lines += ["", f"Goods value: {facts['goods_value']}"]
    if facts["freight_included"] != "$0.00":
        lines.append(f"Freight charges: {facts['freight_included']}")
    if facts["salvage_deducted"] != "$0.00":
        lines.append(f"Less salvage: {facts['salvage_deducted']}")
    lines.append(f"Amount claimed: {facts['claimed_amount']}")
    if facts["liability_capped"]:
        lines.append("The amount claimed reflects the carrier's applicable liability limit.")
    lines += ["", "We request acknowledgment of this claim and payment of the amount claimed.", "", "Enclosures:"]
    lines += [f"- {e}" for e in facts["enclosures"]] or ["- None"]
    lines += ["", "Claims Department, Coastline Fulfillment"]
    return "\n".join(lines)
