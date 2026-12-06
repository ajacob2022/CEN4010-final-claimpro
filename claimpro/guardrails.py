"""Checks every AI draft before a person sees it (FR-08)."""
from __future__ import annotations

import re
from decimal import Decimal

from .models import DOC_LABELS, Claim
from .services import money

USD_RE = re.compile(r"\$\s?([\d,]+(?:\.\d{2})?)")


def _amounts(text: str) -> set[Decimal]:
    return {money(Decimal(m.replace(",", ""))) for m in USD_RE.findall(text)}


def check_draft(letter: str, claim: Claim) -> list[str]:
    inc, val = claim.incident, claim.valuation
    assert val is not None
    issues: list[str] = []

    allowed = {val.claimed_amount, val.goods_value, val.freight_included, val.salvage_deducted, val.gross,
               *val.line_totals.values(), *(money(i.unit_cost) for i in inc.items)}
    if val.liability_cap is not None:
        allowed.add(val.liability_cap)

    found = _amounts(letter)
    if val.claimed_amount not in found:
        issues.append(f"claimed amount {val.claimed_amount} missing")
    for amt in sorted(found - allowed):
        issues.append(f"unexpected amount {amt}")

    if inc.shipment_ref not in letter:
        issues.append("shipment reference missing")
    for item in inc.items:
        if item.sku not in letter:
            issues.append(f"SKU {item.sku} missing")

    attached = {d.doc_type for d in claim.documents}
    low = letter.lower()
    for doc_type, label in DOC_LABELS.items():
        if doc_type not in attached and label.lower() in low:
            issues.append(f"cites unattached document: {label}")
    return issues
