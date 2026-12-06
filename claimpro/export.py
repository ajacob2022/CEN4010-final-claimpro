"""Claim packet export (FR-14)."""
from __future__ import annotations

from .models import DOC_LABELS, Claim
from .services import fmt_usd


def to_json(claim: Claim) -> str:
    return claim.model_dump_json(indent=2)


def to_markdown(claim: Claim) -> str:
    inc = claim.incident
    out = [f"# Claim packet {claim.id}", "",
           f"- Shipment: {inc.shipment_ref}", f"- Carrier: {inc.carrier_id}",
           f"- Type: {inc.claim_type.value}", f"- Status: {claim.status.value}"]
    if claim.deadline:
        out.append(f"- File by: {claim.deadline.filing_deadline} ({claim.deadline.level})")
    if claim.valuation:
        out.append(f"- Amount claimed: {fmt_usd(claim.valuation.claimed_amount)}")
    if claim.checklist:
        out += ["", "## Evidence checklist"]
        for d in claim.checklist.required:
            mark = "x" if d in claim.checklist.present else " "
            out.append(f"- [{mark}] {DOC_LABELS[d]}")
    if claim.draft:
        out += ["", f"## Claim letter ({claim.draft.source})", "", "```", claim.draft.letter, "```"]
    return "\n".join(out) + "\n"
