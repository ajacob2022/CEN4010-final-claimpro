import json
import shutil
from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from claimpro.rules import RuleRegistry, UnknownCarrier, PACK_DIR
from conftest import incident


@pytest.mark.req("FR-01")
def test_incident_captures_all_fields():
    """An incident holds shipment, carrier, mode, type, date, items and freight."""
    inc = incident()
    assert inc.shipment_ref == "BOL-48213" and inc.mode.value == "LTL"
    assert inc.items[0].sku == "LAMP-220" and str(inc.freight_charge) == "142.00"


@pytest.mark.req("FR-02")
@pytest.mark.parametrize("over", [
    {"shipment_ref": ""},
    {"items": []},
    {"items": [{"sku": "X", "quantity_affected": 0, "unit_cost": "5"}]},
    {"items": [{"sku": "X", "quantity_affected": 1, "unit_cost": "-5"}]},
    {"freight_charge": "-1"},
    {"delivery_date": date.today() + timedelta(days=1)},
    {"claim_type": "theft"},
])
def test_invalid_intake_is_rejected(over):
    """Empty refs, no items, zero qty, negative money, future dates and unknown types fail."""
    with pytest.raises(ValidationError):
        incident(**over)


@pytest.mark.req("FR-02")
def test_unknown_carrier_raises(rules):
    """Looking up a carrier with no rule pack raises UnknownCarrier."""
    with pytest.raises(UnknownCarrier):
        rules.get("no-such-carrier")


@pytest.mark.req("NFR-05")
def test_new_carrier_is_data_not_code(tmp_path):
    """Dropping a new JSON rule pack in the folder adds a carrier with no code change."""
    for p in PACK_DIR.glob("*.json"):
        shutil.copy(p, tmp_path)
    pack = json.loads((tmp_path / "parceljet.json").read_text())
    pack.update(carrier_id="bayline-parcel", carrier_name="Bayline Parcel (sample)", filing_window={"days": 45})
    (tmp_path / "bayline.json").write_text(json.dumps(pack))
    reg = RuleRegistry(tmp_path)
    assert "bayline-parcel" in reg.ids() and reg.get("bayline-parcel").filing_window.days == 45
