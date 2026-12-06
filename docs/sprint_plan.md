# Sprint plan

Capacity 15 points per 2-week sprint.

## Sprint 1 (14 points)

- FR-01 Record an incident [Must, 2 pts, models/api]
- FR-02 Validate intake [Must, 2 pts, models/api]
- FR-03 Attach typed documents [Must, 2 pts, api]
- FR-04 Evidence checklist [Must, 3 pts, services/EvidenceAgent]
- FR-05 Filing deadline and alert levels [Must, 3 pts, services/DeadlineAgent]
- NFR-05 Rule packs as data; 80% coverage [NFR, 1 pts, rules]
- NFR-07 Python 3.11+ and SQLite [NFR, 1 pts, all]

## Sprint 2 (13 points)

- FR-06 Claim valuation with liability cap [Must, 5 pts, services/ValuationAgent]
- FR-07 AI-drafted claim letter with fallback [Must, 5 pts, llm/DraftingAgent]
- NFR-02 AI failure never blocks [NFR, 2 pts, agents/llm]
- NFR-08 Valuation computed in code [NFR, 1 pts, services]

## Sprint 3 (13 points)

- FR-08 Guardrail check of AI drafts [Must, 5 pts, guardrails/GuardrailAgent]
- FR-09 Human approval, Manager over $5,000 [Must, 3 pts, lifecycle/api]
- FR-10 Claim lifecycle state machine [Must, 3 pts, lifecycle]
- NFR-03 Roles and no personal data to AI [NFR, 2 pts, lifecycle/llm]

## Sprint 4 (10 points)

- FR-13 Audit log [Must, 2 pts, repository/agents]
- NFR-01 Performance [NFR, 1 pts, api]
- NFR-04 Append-only audit [NFR, 1 pts, repository]
- NFR-06 Usability: one-screen flow [NFR, 2 pts, ui]
- FR-11 Carrier response dates [Should, 1 pts, services/api]
- FR-12 Open claims sorted by deadline [Should, 2 pts, api/ui]
- FR-14 Export claim packet [Could, 1 pts, export]
- US-1 Associate reports with photo [Story, 0 pts, api]
- US-2 Missing documents named [Story, 0 pts, api]
- US-3 Draft matches valuation [Story, 0 pts, api]
- US-4 High value routed to Manager [Story, 0 pts, api]
- US-5 Critical claims listed first [Story, 0 pts, api]

## Warnings

- None
