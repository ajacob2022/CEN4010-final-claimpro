from datetime import date, timedelta

import pytest

from claimpro.services import filing_deadline, value_claim


@pytest.mark.req("FR-05")
def test_fedex_counts_from_ship_date_and_varies_by_type(make_claim, rules):
    shipped = date(2026, 1, 10)
    kw = dict(carrier_id="fedex", mode="PARCEL", ship_date=shipped, delivery_date=date(2026, 1, 14))
    damage = filing_deadline(make_claim(claim_type="damage", **kw), rules.get("fedex"), shipped)
    loss = filing_deadline(make_claim(claim_type="loss", **kw), rules.get("fedex"), shipped)
    assert damage.filing_deadline == shipped + timedelta(days=60)
    assert loss.filing_deadline == date(2026, 10, 10)


@pytest.mark.req("FR-05")
def test_usps_loss_has_waiting_period_and_refunds_postage(make_claim, rules):
    shipped = date(2026, 1, 10)
    claim = make_claim(carrier_id="usps", mode="PARCEL", claim_type="loss", ship_date=shipped,
                       delivery_date=date(2026, 1, 14), declared_value="1000")
    assert filing_deadline(claim, rules.get("usps"), shipped).earliest_filing == date(2026, 1, 25)
    assert str(value_claim(claim, rules.get("usps")).freight_included) == "142.00"


@pytest.mark.req("FR-06")
def test_odfl_per_pound_and_per_claim_caps(make_claim, rules):
    items = [{"sku": "X", "quantity_affected": 1, "unit_cost": "90000", "unit_weight_lb": "20000"}]
    claim = make_claim(carrier_id="odfl", items=items)
    assert str(value_claim(claim, rules.get("odfl")).claimed_amount) == "50000.00"
