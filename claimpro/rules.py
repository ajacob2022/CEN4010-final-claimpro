"""Carrier rule packs loaded from JSON (NFR-05: new carrier = new file, no code change)."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from .models import ClaimType, DocType, Mode

PACK_DIR = Path(__file__).parent / "rule_packs"


class FilingWindow(BaseModel):
    months: int = Field(default=0, ge=0, le=120)
    days: int = Field(default=0, ge=0, le=3650)


class Liability(BaseModel):
    type: Literal["per_lb", "declared_value", "none"]
    limit_per_lb: Optional[Decimal] = Field(default=None, gt=0)
    default_declared_value: Optional[Decimal] = Field(default=None, gt=0)
    max_per_claim: Optional[Decimal] = Field(default=None, gt=0)

    @model_validator(mode="after")
    def per_lb_needs_limit(self):
        if self.type == "per_lb" and self.limit_per_lb is None:
            raise ValueError("a per-pound limit needs a dollar amount per pound")
        return self


class RulePack(BaseModel):
    carrier_id: str
    carrier_name: str = Field(min_length=1)
    mode: Mode
    filing_window: FilingWindow
    filing_window_by_type: dict[ClaimType, FilingWindow] = {}  # overrides filing_window
    count_from: Literal["delivery_date", "ship_date"] = "delivery_date"
    loss_wait_days: int = Field(default=0, ge=0)  # earliest a loss claim may be filed, counted like the deadline
    include_freight_charge: bool
    freight_claim_types: Optional[list[ClaimType]] = None  # None: every claim type
    liability: Liability
    required_documents: dict[ClaimType, list[DocType]]
    notes: str = ""

    @model_validator(mode="after")
    def windows_not_empty(self):
        for w in (self.filing_window, *self.filing_window_by_type.values()):
            if not (w.months or w.days):
                raise ValueError("a filing window needs at least one month or day")
        return self


class UnknownCarrier(KeyError):
    pass


class RuleRegistry:
    def __init__(self, directory: Path = PACK_DIR):
        self._packs: dict[str, RulePack] = {}
        self._paths: dict[str, Path] = {}
        for path in sorted(directory.glob("*.json")):
            pack = RulePack.model_validate(json.loads(path.read_text()))
            self._packs[pack.carrier_id] = pack
            self._paths[pack.carrier_id] = path

    def save(self, pack: RulePack) -> None:
        """Write an edited pack back to the file it was loaded from."""
        self.get(pack.carrier_id)
        path = self._paths[pack.carrier_id]
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(pack.model_dump(mode="json", exclude_defaults=True), indent=2) + "\n")
        tmp.replace(path)
        self._packs[pack.carrier_id] = pack

    def get(self, carrier_id: str) -> RulePack:
        try:
            return self._packs[carrier_id]
        except KeyError:
            raise UnknownCarrier(carrier_id) from None

    def ids(self) -> list[str]:
        return sorted(self._packs)

    def all(self) -> list[RulePack]:
        return [self._packs[k] for k in self.ids()]
