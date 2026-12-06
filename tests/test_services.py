from datetime import date, timedelta
from decimal import Decimal

import pytest

from claimpro.models import DocType
from claimpro.services import add_months, build_checklist, filing_deadline, response_dates, value_claim
from conftest import TODAY


# ---------- FR-04 evidence checklist ----------
@pytest.mark.req("FR-04")
def test_checklist_complete_for_ltl_damage(make_claim, rules):
    """LTL damage claim with BOL, POD, invoice and photos is 100% complete."""
    c = make_claim()
    cl = build_checklist(c, rules.get("gulfstream-ltl"))
    assert cl.completeness_pct == 100 and cl.missing == []


@pytest.mark.req("FR-04")
def test_checklist_names_missing_documents(make_claim, rules):
    """Missing POD and photos are named and completeness is 50%."""
    c = make_claim(docs=(DocType.BOL, DocType.INVOICE))
    cl = build_checklist(c, rules.get("gulfstream-ltl"))
    assert cl.completeness_pct == 50
    assert cl.missing == [DocType.POD, DocType.PHOTOS]


@pytest.mark.req("FR-04", "NFR-05")
def test_checklist_depends_on_carrier_and_type(make_claim, rules):
    """Parcel loss needs only the invoice; LTL shortage needs a packing list."""
    parcel = make_claim(docs=(DocType.INVOICE,), carrier_id="parceljet", mode="PARCEL", claim_type="loss")
    assert build_checklist(parcel, rules.get("parceljet")).completeness_pct == 100
    short = make_claim(claim_type="shortage")
    assert DocType.PACKING_LIST in build_checklist(short, rules.get("gulfstream-ltl")).missing


# ---------- FR-05 deadlines ----------
@pytest.mark.req("FR-05")
def test_ltl_deadline_is_nine_months_after_delivery(make_claim, rules):
    """Delivered 2026-11-02 on a 9-month window: file by 2027-08-02."""
    d = filing_deadline(make_claim(), rules.get("gulfstream-ltl"), TODAY)
    assert d.filing_deadline == date(2027, 8, 2)
    assert d.days_remaining == 246 and d.level == "OK"


@pytest.mark.req("FR-05")
@pytest.mark.parametrize("days_left,level", [(31, "OK"), (30, "Warning"), (8, "Warning"),
                                              (7, "Critical"), (0, "Critical"), (-1, "Expired")])
def test_deadline_levels_at_boundaries(make_claim, rules, days_left, level):
    """Warning at 30 days or less, Critical at 7 or less, Expired after the deadline."""
    pack = rules.get("parceljet")  # 60-day window
    c = make_claim(carrier_id="parceljet", mode="PARCEL", delivery_date=TODAY - timedelta(days=60 - days_left))
    d = filing_deadline(c, pack, TODAY)
    assert d.days_remaining == days_left and d.level == level


@pytest.mark.req("FR-05")
def test_add_months_clamps_to_month_end():
    """May 31 plus 9 months is Feb 29 in a leap year, Feb 28 otherwise."""
    assert add_months(date(2027, 5, 31), 9) == date(2028, 2, 29)
    assert add_months(date(2026, 5, 31), 9) == date(2027, 2, 28)


# ---------- FR-11 carrier response dates ----------
@pytest.mark.req("FR-11")
def test_response_dates_30_and_120_days():
    """Acknowledgment due 30 days after filing, disposition 120 days after."""
    ack, disp = response_dates(date(2026, 12, 1))
    assert ack == date(2026, 12, 31) and disp == date(2027, 3, 31)


# ---------- FR-06 / NFR-08 valuation ----------
@pytest.mark.req("FR-06", "NFR-08")
def test_ltl_value_includes_freight(make_claim, rules):
    """6 x $84.50 = $507.00 goods + $142.00 freight = $649.00 claimed."""
    v = value_claim(make_claim(), rules.get("gulfstream-ltl"))
    assert v.goods_value == Decimal("507.00") and v.freight_included == Decimal("142.00")
    assert v.claimed_amount == Decimal("649.00") and not v.capped


@pytest.mark.req("FR-06")
def test_salvage_is_deducted(make_claim, rules):
    """$75 salvage reduces the claim to $574.00."""
    v = value_claim(make_claim(salvage_value="75"), rules.get("gulfstream-ltl"))
    assert v.claimed_amount == Decimal("574.00")


@pytest.mark.req("FR-06")
def test_ltl_per_pound_cap(make_claim, rules):
    """Light, valuable goods: 2 lb x 6 x $25/lb caps the claim at $300.00."""
    c = make_claim(items=[{"sku": "CAM-9", "quantity_affected": 6, "unit_cost": "400", "unit_weight_lb": "2"}])
    v = value_claim(c, rules.get("gulfstream-ltl"))
    assert v.gross == Decimal("2542.00") and v.liability_cap == Decimal("300.00")
    assert v.claimed_amount == Decimal("300.00") and v.capped


@pytest.mark.req("FR-06")
def test_parcel_excludes_freight_and_uses_declared_value(make_claim, rules):
    """Parcel pack leaves freight out and caps at the declared value."""
    pack = rules.get("parceljet")
    c = make_claim(carrier_id="parceljet", mode="PARCEL", declared_value="250")
    v = value_claim(c, pack)
    assert v.freight_included == Decimal("0.00")
    assert v.claimed_amount == Decimal("250.00") and v.capped
    default = value_claim(make_claim(carrier_id="parceljet", mode="PARCEL"), pack)
    assert default.claimed_amount == Decimal("100.00")


@pytest.mark.req("NFR-08")
def test_rounding_is_half_up_to_cents(make_claim, rules):
    """3 x $0.335 rounds to $1.01, never left as a float."""
    c = make_claim(items=[{"sku": "PEN", "quantity_affected": 3, "unit_cost": "0.335", "unit_weight_lb": "1"}],
                   freight_charge="0")
    assert value_claim(c, rules.get("gulfstream-ltl")).claimed_amount == Decimal("1.01")


@pytest.mark.req("FR-06")
def test_salvage_cannot_make_claim_negative(make_claim, rules):
    """Salvage larger than the loss gives $0.00, not a negative claim."""
    v = value_claim(make_claim(salvage_value="5000"), rules.get("gulfstream-ltl"))
    assert v.claimed_amount == Decimal("0.00")
