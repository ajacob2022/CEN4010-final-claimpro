"""Runtime agent pipeline: each agent does one job and reports to the orchestrator,
which writes every step to the audit log (FR-13). A person approves at the end (FR-09)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Optional

from .guardrails import check_draft
from .llm import SYSTEM_PROMPT, DraftError, LLMClient, build_prompt, claim_facts, template_letter
from .models import Claim, Draft, Status
from .rules import RulePack, RuleRegistry
from .services import build_checklist, filing_deadline, value_claim

AuditFn = Callable[[str, str, str], None]  # (actor, action, detail)


@dataclass
class StepResult:
    agent: str
    ok: bool
    summary: str
    ms: float


@dataclass
class PipelineResult:
    claim: Claim
    steps: list[StepResult] = field(default_factory=list)

    @property
    def ready_for_review(self) -> bool:
        return self.claim.status == Status.READY


class IntakeAgent:
    name = "IntakeAgent"

    def run(self, claim: Claim, pack: RulePack, **_) -> str:
        if claim.incident.mode != pack.mode:
            raise ValueError(f"mode {claim.incident.mode.value} does not match carrier mode {pack.mode.value}")
        return f"{len(claim.incident.items)} line item(s) validated for {pack.carrier_name}"


class EvidenceAgent:
    name = "EvidenceAgent"

    def run(self, claim: Claim, pack: RulePack, **_) -> str:
        claim.checklist = build_checklist(claim, pack)
        miss = ", ".join(d.value for d in claim.checklist.missing) or "none"
        return f"{claim.checklist.completeness_pct}% complete; missing: {miss}"


class DeadlineAgent:
    name = "DeadlineAgent"

    def run(self, claim: Claim, pack: RulePack, today: Optional[date] = None, **_) -> str:
        claim.deadline = filing_deadline(claim, pack, today)
        d = claim.deadline
        return f"file by {d.filing_deadline.isoformat()} ({d.days_remaining} days, {d.level})"


class ValuationAgent:
    name = "ValuationAgent"

    def run(self, claim: Claim, pack: RulePack, **_) -> str:
        claim.valuation = value_claim(claim, pack)
        v = claim.valuation
        return f"claim {v.claimed_amount} (gross {v.gross}{', capped' if v.capped else ''})"


class DraftingAgent:
    """Tries the AI model up to `attempts` times; any error or guardrail failure
    falls back to the deterministic template (NFR-02)."""

    name = "DraftingAgent"

    def __init__(self, client: Optional[LLMClient], attempts: int = 2):
        self.client, self.attempts = client, attempts

    def run(self, claim: Claim, pack: RulePack, audit: AuditFn, **_) -> str:
        facts = claim_facts(claim, pack)
        if self.client is not None:
            for n in range(1, self.attempts + 1):
                try:
                    letter = self.client.complete(SYSTEM_PROMPT, build_prompt(facts))
                except DraftError as exc:
                    audit(self.name, "llm_error", f"attempt {n}: {exc}")
                    continue
                issues = check_draft(letter, claim)
                if not issues:
                    claim.draft = Draft(letter=letter, source="llm", guardrail_passed=True)
                    return f"AI draft accepted on attempt {n}"
                audit(self.name, "llm_draft_rejected", f"attempt {n}: {'; '.join(issues)}")
        letter = template_letter(facts)
        issues = check_draft(letter, claim)
        claim.draft = Draft(letter=letter, source="template", guardrail_passed=not issues, guardrail_issues=issues)
        audit(self.name, "template_fallback", "used deterministic template")
        return "template draft used"


class GuardrailAgent:
    name = "GuardrailAgent"

    def run(self, claim: Claim, pack: RulePack, **_) -> str:
        assert claim.draft is not None
        issues = check_draft(claim.draft.letter, claim)
        claim.draft.guardrail_issues = issues
        claim.draft.guardrail_passed = not issues
        return "passed" if not issues else "failed: " + "; ".join(issues)


class Orchestrator:
    def __init__(self, rules: RuleRegistry, client: Optional[LLMClient] = None):
        self.rules = rules
        self.agents = [IntakeAgent(), EvidenceAgent(), DeadlineAgent(), ValuationAgent(),
                       DraftingAgent(client), GuardrailAgent()]

    def run(self, claim: Claim, audit: AuditFn, today: Optional[date] = None) -> PipelineResult:
        pack = self.rules.get(claim.incident.carrier_id)
        result = PipelineResult(claim)
        for agent in self.agents:
            t0 = time.perf_counter()
            summary = agent.run(claim, pack, today=today, audit=audit)
            ms = (time.perf_counter() - t0) * 1000
            result.steps.append(StepResult(agent.name, True, summary, ms))
            audit(agent.name, "step", summary)

        ready = (claim.draft and claim.draft.guardrail_passed and claim.checklist
                 and not claim.checklist.missing and claim.deadline and claim.deadline.level != "Expired")
        if ready and claim.status == Status.DRAFT:
            claim.status = Status.READY
            audit("Orchestrator", "status", f"{Status.DRAFT.value} -> {Status.READY.value}")
        elif not ready:
            audit("Orchestrator", "held_in_draft", "missing evidence, expired deadline or failed guardrail")
        return result
