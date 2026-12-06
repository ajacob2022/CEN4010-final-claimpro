"""Deterministic business services: evidence (FR-04), deadlines (FR-05, FR-11),
valuation (FR-06, NFR-08). None of these call the AI model."""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .models import Checklist, Claim, ClaimType, DeadlineInfo, Valuation
from .rules import RulePack

CENT = Decimal("0.01")
WARNING_DAYS = 30
CRITICAL_DAYS = 7
ACK_DAYS = 30          # 49 CFR 370.5
DISPOSITION_DAYS = 120  # 49 CFR 370.9


def money(x: Decimal) -> Decimal:
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


# ---------- FR-04 evidence checklist ----------
def build_checklist(claim: Claim, pack: RulePack) -> Checklist:
    required = list(pack.required_documents.get(claim.incident.claim_type, []))
    have = {d.doc_type for d in claim.documents}
    present = [d for d in required if d in have]
    missing = [d for d in required if d not in have]
    pct = 100 if not required else round(100 * len(present) / len(required))
    return Checklist(required=required, present=present, missing=missing, completeness_pct=pct)


# ---------- FR-05 filing deadline ----------
def filing_deadline(claim: Claim, pack: RulePack, today: date | None = None) -> DeadlineInfo:
    today = today or date.today()
    inc = claim.incident
    base = getattr(inc, pack.count_from)
    if base is None:
        raise ValueError(f"{pack.carrier_name} needs a {pack.count_from}")
    window = pack.filing_window_by_type.get(inc.claim_type, pack.filing_window)
    deadline = add_months(base, window.months) + timedelta(days=window.days)
    earliest = None
    if inc.claim_type == ClaimType.LOSS and pack.loss_wait_days:
        earliest = base + timedelta(days=pack.loss_wait_days)
    remaining = (deadline - today).days
    if remaining < 0:
        level = "Expired"
    elif remaining <= CRITICAL_DAYS:
        level = "Critical"
    elif remaining <= WARNING_DAYS:
        level = "Warning"
    else:
        level = "OK"
    return DeadlineInfo(filing_deadline=deadline, days_remaining=remaining, level=level,
                        earliest_filing=earliest)


# ---------- FR-11 carrier response dates ----------
def response_dates(filed: date) -> tuple[date, date]:
    return filed + timedelta(days=ACK_DAYS), filed + timedelta(days=DISPOSITION_DAYS)


# ---------- FR-06 valuation ----------
def value_claim(claim: Claim, pack: RulePack) -> Valuation:
    inc = claim.incident
    line_totals = {i.sku: money(i.unit_cost * i.quantity_affected) for i in inc.items}
    goods = money(sum(line_totals.values(), Decimal("0")))
    refunds_freight = pack.include_freight_charge and (
        pack.freight_claim_types is None or inc.claim_type in pack.freight_claim_types)
    freight = money(inc.freight_charge) if refunds_freight else Decimal("0.00")
    salvage = money(inc.salvage_value)
    gross = money(max(Decimal("0"), goods + freight - salvage))

    cap = None
    lia = pack.liability
    if lia.type == "per_lb" and lia.limit_per_lb is not None:
        weight = sum((i.unit_weight_lb * i.quantity_affected for i in inc.items), Decimal("0"))
        if weight > 0:
            cap = money(weight * lia.limit_per_lb)
    elif lia.type == "declared_value":
        cap = money(inc.declared_value or lia.default_declared_value or gross)

    if lia.max_per_claim is not None:
        cap = money(min(cap, lia.max_per_claim) if cap is not None else lia.max_per_claim)

    claimed = min(gross, cap) if cap is not None else gross
    return Valuation(
        goods_value=goods,
        freight_included=freight,
        salvage_deducted=salvage,
        gross=gross,
        liability_cap=cap,
        claimed_amount=money(claimed),
        capped=cap is not None and cap < gross,
        line_totals=line_totals,
    )


def fmt_usd(x: Decimal) -> str:
    return f"${money(x):,.2f}"
