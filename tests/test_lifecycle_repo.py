import sqlite3

import pytest

from claimpro.lifecycle import TRANSITIONS, PermissionDenied, TransitionError, check_approver, move
from claimpro.models import AuditEntry, Draft, Role, Status
from claimpro.repository import Repository
from claimpro.services import value_claim


@pytest.mark.req("FR-10")
def test_happy_path_transitions(make_claim):
    """Draft to Ready to Approved to Filed to Acknowledged to Paid is allowed."""
    c = make_claim()
    for s in [Status.READY, Status.APPROVED, Status.FILED, Status.ACKNOWLEDGED, Status.PAID]:
        move(c, s)
    assert c.status == Status.PAID


@pytest.mark.req("FR-10")
@pytest.mark.parametrize("start,target", [(Status.DRAFT, Status.APPROVED), (Status.DRAFT, Status.FILED),
                                          (Status.READY, Status.FILED), (Status.PAID, Status.DRAFT),
                                          (Status.DENIED, Status.PAID)])
def test_illegal_transitions_blocked(make_claim, start, target):
    """Skipping review, filing unapproved claims or reopening closed ones is refused."""
    c = make_claim()
    c.status = start
    with pytest.raises(TransitionError):
        move(c, target)


@pytest.mark.req("FR-10")
def test_terminal_states_have_no_exits():
    """Paid, Settled and Denied are final."""
    assert all(not TRANSITIONS[s] for s in (Status.PAID, Status.SETTLED, Status.DENIED))


def ready_claim(make_claim, rules, **over):
    c = make_claim(**over)
    c.valuation = value_claim(c, rules.get(c.incident.carrier_id))
    c.draft = Draft(letter="x", source="template", guardrail_passed=True)
    c.status = Status.READY
    return c


@pytest.mark.req("FR-09", "NFR-03")
def test_associate_cannot_approve(make_claim, rules):
    """Only Specialists and Managers approve."""
    with pytest.raises(PermissionDenied):
        check_approver(ready_claim(make_claim, rules), Role.ASSOCIATE)


@pytest.mark.req("FR-09")
def test_high_value_needs_manager(make_claim, rules):
    """A $6,760.00 claim is refused for a Specialist and allowed for a Manager."""
    c = ready_claim(make_claim, rules, items=[{"sku": "TV-65", "quantity_affected": 8,
                                                "unit_cost": "827.25", "unit_weight_lb": "60"}])
    assert str(c.valuation.claimed_amount) == "6760.00"
    with pytest.raises(PermissionDenied):
        check_approver(c, Role.SPECIALIST)
    check_approver(c, Role.MANAGER)


@pytest.mark.req("FR-09")
def test_exactly_5000_is_specialist_level(make_claim, rules):
    """The Manager rule applies over $5,000, so $5,000.00 itself is Specialist-approvable."""
    c = ready_claim(make_claim, rules, items=[{"sku": "B", "quantity_affected": 1, "unit_cost": "4858",
                                               "unit_weight_lb": "500"}])
    assert str(c.valuation.claimed_amount) == "5000.00"
    check_approver(c, Role.SPECIALIST)


@pytest.mark.req("FR-08", "FR-09")
def test_failed_guardrail_blocks_approval(make_claim, rules):
    """A draft that failed guardrails cannot be approved by anyone."""
    c = ready_claim(make_claim, rules)
    c.draft.guardrail_passed = False
    with pytest.raises(TransitionError):
        check_approver(c, Role.MANAGER)


@pytest.mark.req("FR-05", "FR-09")
def test_expired_deadline_blocks_approval(make_claim, rules):
    """A claim past its filing deadline cannot be approved."""
    from claimpro.models import DeadlineInfo
    from datetime import date
    c = ready_claim(make_claim, rules)
    c.deadline = DeadlineInfo(filing_deadline=date(2026, 1, 1), days_remaining=-332, level="Expired")
    with pytest.raises(TransitionError, match="deadline"):
        check_approver(c, Role.MANAGER)


@pytest.mark.req("FR-13", "NFR-04")
def test_audit_is_append_only(make_claim):
    """Audit rows can be added and read but SQLite refuses UPDATE and DELETE."""
    repo = Repository()
    repo.log(AuditEntry(claim_id="CLM-1", actor="maria", action="created"))
    assert repo.audit("CLM-1")[0].action == "created"
    for sql in ("UPDATE audit SET action='x'", "DELETE FROM audit"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            repo.raw().execute(sql)


def test_repository_round_trip(make_claim):
    """A saved claim loads back identical."""
    repo, c = Repository(), make_claim()
    repo.save(c)
    assert repo.get(c.id) == c and repo.get("nope") is None
