"""Claim state machine and role rules (FR-09, FR-10, NFR-03)."""
from __future__ import annotations

from decimal import Decimal

from .models import Claim, Role, Status

HIGH_VALUE = Decimal("5000.00")

TRANSITIONS: dict[Status, set[Status]] = {
    Status.DRAFT: {Status.READY},
    Status.READY: {Status.APPROVED, Status.DRAFT},  # reject sends back to Draft
    Status.APPROVED: {Status.FILED},
    Status.FILED: {Status.ACKNOWLEDGED, Status.PAID, Status.SETTLED, Status.DENIED},
    Status.ACKNOWLEDGED: {Status.PAID, Status.SETTLED, Status.DENIED},
    Status.PAID: set(),
    Status.SETTLED: set(),
    Status.DENIED: set(),
}

TERMINAL = {Status.PAID, Status.SETTLED, Status.DENIED}

CARRIER_EVENTS = {Status.ACKNOWLEDGED, Status.PAID, Status.SETTLED, Status.DENIED}


class TransitionError(ValueError):
    pass


class PermissionDenied(PermissionError):
    pass


def require(role: Role, *allowed: Role) -> None:
    if role not in allowed:
        raise PermissionDenied(f"{role.value} cannot do this; needs {', '.join(r.value for r in allowed)}")


def move(claim: Claim, target: Status) -> None:
    if target not in TRANSITIONS[claim.status]:
        raise TransitionError(f"cannot go from {claim.status.value} to {target.value}")
    claim.status = target


def check_approver(claim: Claim, role: Role) -> None:
    require(role, Role.SPECIALIST, Role.MANAGER)
    if claim.valuation and claim.valuation.claimed_amount > HIGH_VALUE and role != Role.MANAGER:
        raise PermissionDenied(f"claims over ${HIGH_VALUE:,.2f} need Manager approval")
    if claim.deadline and claim.deadline.level == "Expired":
        raise TransitionError("filing deadline has passed")
    if not (claim.draft and claim.draft.guardrail_passed):
        raise TransitionError("draft has not passed guardrail checks")
