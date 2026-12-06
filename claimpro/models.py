"""Domain models for CLaiMpro (FR-01, FR-03, FR-10, FR-13)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class Mode(str, Enum):
    LTL = "LTL"
    PARCEL = "PARCEL"


class ClaimType(str, Enum):
    DAMAGE = "damage"
    LOSS = "loss"
    SHORTAGE = "shortage"


class DocType(str, Enum):
    BOL = "bol"
    POD = "pod"
    INVOICE = "commercial_invoice"
    PHOTOS = "photos"
    INSPECTION = "inspection_report"
    PACKING_LIST = "packing_list"


DOC_LABELS = {
    DocType.BOL: "Bill of lading",
    DocType.POD: "Proof of delivery",
    DocType.INVOICE: "Commercial invoice",
    DocType.PHOTOS: "Photos of damage",
    DocType.INSPECTION: "Inspection report",
    DocType.PACKING_LIST: "Packing list",
}


class Status(str, Enum):
    DRAFT = "Draft"
    READY = "Ready for review"
    APPROVED = "Approved"
    FILED = "Filed"
    ACKNOWLEDGED = "Acknowledged"
    PAID = "Paid"
    SETTLED = "Settled"
    DENIED = "Denied"


class Role(str, Enum):
    ASSOCIATE = "Associate"
    SPECIALIST = "Specialist"
    MANAGER = "Manager"


class LineItem(BaseModel):
    sku: str = Field(min_length=1)
    description: str = ""
    quantity_affected: int = Field(gt=0)
    unit_cost: Decimal = Field(gt=0)
    unit_weight_lb: Decimal = Field(default=Decimal("0"), ge=0)


class Document(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    doc_type: DocType
    filename: str = Field(min_length=1)
    uploaded_by: str = "unknown"
    uploaded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class IncidentInput(BaseModel):
    """What a user submits to open a claim (FR-01)."""

    shipment_ref: str = Field(min_length=1)
    carrier_id: str = Field(min_length=1)
    mode: Mode
    claim_type: ClaimType
    delivery_date: date  # actual delivery, or scheduled delivery for a loss
    ship_date: Optional[date] = None  # some carriers count the deadline from this
    client: str = Field(min_length=1)
    items: list[LineItem] = Field(min_length=1)
    freight_charge: Decimal = Field(default=Decimal("0"), ge=0)
    salvage_value: Decimal = Field(default=Decimal("0"), ge=0)
    declared_value: Optional[Decimal] = Field(default=None, gt=0)
    notes: str = ""

    @field_validator("delivery_date", "ship_date")
    @classmethod
    def not_in_future(cls, v: Optional[date]) -> Optional[date]:  # FR-02
        if v is not None and v > date.today():
            raise ValueError("date cannot be in the future")
        return v


class Valuation(BaseModel):
    goods_value: Decimal
    freight_included: Decimal
    salvage_deducted: Decimal
    gross: Decimal
    liability_cap: Optional[Decimal]
    claimed_amount: Decimal
    capped: bool
    line_totals: dict[str, Decimal]


class Checklist(BaseModel):
    required: list[DocType]
    present: list[DocType]
    missing: list[DocType]
    completeness_pct: int


class DeadlineInfo(BaseModel):
    filing_deadline: date
    days_remaining: int
    level: str  # OK | Warning | Critical | Expired
    earliest_filing: Optional[date] = None


class Draft(BaseModel):
    letter: str
    source: str  # "llm" or "template"
    guardrail_passed: bool
    guardrail_issues: list[str] = []


class Claim(BaseModel):
    id: str = Field(default_factory=lambda: "CLM-" + uuid.uuid4().hex[:8].upper())
    incident: IncidentInput
    status: Status = Status.DRAFT
    documents: list[Document] = []
    checklist: Optional[Checklist] = None
    deadline: Optional[DeadlineInfo] = None
    valuation: Optional[Valuation] = None
    draft: Optional[Draft] = None
    approved_by: Optional[str] = None
    review_comment: str = ""
    carrier_claim_number: Optional[str] = None
    filed_date: Optional[date] = None
    ack_due: Optional[date] = None
    disposition_due: Optional[date] = None
    recovered_amount: Decimal = Decimal("0")
    created_by: str = "unknown"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuditEntry(BaseModel):
    claim_id: str
    actor: str
    action: str
    detail: str = ""
    at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
