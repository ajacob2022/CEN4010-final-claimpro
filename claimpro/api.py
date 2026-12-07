"""REST API and single-page UI (FR-01..FR-14).

Prototype auth: the caller's name and role arrive in X-User / X-Role headers.
A production build would take them from the company SSO token instead."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel

from . import export
from .agents import Orchestrator
from .lifecycle import CARRIER_EVENTS, TERMINAL, PermissionDenied, TransitionError, check_approver, move, require
from .llm import AnthropicClient, DraftError, LLMClient
from .models import AuditEntry, Claim, DocType, Document, IncidentInput, Role, Status
from .repository import Repository
from .rules import RulePack, RuleRegistry, UnknownCarrier
from .services import money, response_dates
from .uploads import ALLOWED, MAX_BYTES, check_file

STATIC = Path(__file__).parent / "static"


class Actor(BaseModel):
    user: str
    role: Role


def actor(x_user: str = Header("anonymous"), x_role: Role = Header(Role.ASSOCIATE)) -> Actor:
    return Actor(user=x_user, role=x_role)


class DocIn(BaseModel):
    doc_type: DocType
    filename: str


class ReviewIn(BaseModel):
    comment: str = ""


class FileIn(BaseModel):
    carrier_claim_number: str
    filed_date: date


class ResponseIn(BaseModel):
    event: Status  # Acknowledged | Paid | Settled | Denied
    amount: Decimal = Decimal("0")


def default_client() -> Optional[LLMClient]:
    try:
        return AnthropicClient()
    except DraftError:
        return None  # no key: template drafting only


def create_app(repo: Optional[Repository] = None, rules: Optional[RuleRegistry] = None,
               client: Optional[LLMClient] = "default",  # type: ignore[assignment]
               clock: Callable[[], date] = date.today) -> FastAPI:
    repo = repo or Repository()
    rules = rules or RuleRegistry()
    client = default_client() if client == "default" else client
    orch = Orchestrator(rules, client)
    app = FastAPI(title="CLaiMpro", version="0.1.0")
    app.state.repo, app.state.rules = repo, rules

    @app.exception_handler(PermissionDenied)
    async def _403(_: Request, exc: PermissionDenied):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(TransitionError)
    async def _409(_: Request, exc: TransitionError):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    def load(claim_id: str) -> Claim:
        c = repo.get(claim_id)
        if c is None:
            raise HTTPException(404, f"claim {claim_id} not found")
        return c

    def log(claim_id: str, who: str, action: str, detail: str = "") -> None:
        repo.log(AuditEntry(claim_id=claim_id, actor=who, action=action, detail=detail))

    @app.get("/")
    def ui():
        return FileResponse(STATIC / "index.html")

    @app.get("/carriers")
    def carriers():
        return [{"carrier_id": p.carrier_id, "name": p.carrier_name, "mode": p.mode, "notes": p.notes} for p in rules.all()]

    @app.get("/carriers/rules")
    def carrier_rules():
        return rules.all()

    @app.put("/carriers/{carrier_id}/rules")
    def update_rules(carrier_id: str, pack: RulePack, who: Actor = Depends(actor)):
        require(who.role, Role.MANAGER)  # caps change claim amounts, and so who must approve
        try:
            old = rules.get(carrier_id)
        except UnknownCarrier:
            raise HTTPException(404, f"unknown carrier {carrier_id}")
        if pack.carrier_id != carrier_id or pack.mode != old.mode:
            raise HTTPException(422, "carrier id and mode cannot be changed")
        rules.save(pack)
        for claim in repo.all():  # reviewed under the old rules, so check again
            if claim.incident.carrier_id == carrier_id and claim.status == Status.READY:
                move(claim, Status.DRAFT)
                repo.save(claim)
                log(claim.id, who.user, "rules_changed", "returned to Draft")
        return pack

    @app.post("/claims", status_code=201)
    def create_claim(inc: IncidentInput, who: Actor = Depends(actor)):
        try:
            pack = rules.get(inc.carrier_id)  # FR-02: carrier must be known
        except UnknownCarrier:
            raise HTTPException(422, f"unknown carrier {inc.carrier_id}")
        if pack.mode != inc.mode:
            raise HTTPException(422, f"{pack.carrier_name} is a {pack.mode.value} carrier")
        if pack.count_from == "ship_date" and inc.ship_date is None:
            raise HTTPException(422, f"{pack.carrier_name} needs a ship_date")
        if inc.ship_date and inc.ship_date > inc.delivery_date:
            raise HTTPException(422, "ship_date cannot be after delivery_date")
        claim = Claim(incident=inc, created_by=who.user)
        repo.save(claim)
        log(claim.id, who.user, "created", f"{inc.claim_type.value} claim for {inc.shipment_ref}")
        return claim

    @app.get("/claims")
    def list_claims(include_closed: bool = False):  # FR-12
        claims = repo.all()
        shown = [c for c in claims if include_closed or c.status not in TERMINAL]
        shown.sort(key=lambda c: c.deadline.days_remaining if c.deadline else 10**6)
        claimed = sum((c.valuation.claimed_amount for c in claims if c.valuation), Decimal("0"))
        recovered = sum((c.recovered_amount for c in claims), Decimal("0"))
        return {"claims": shown, "totals": {"claimed": str(money(claimed)), "recovered": str(money(recovered)),
                                            "open": sum(1 for c in claims if c.status not in TERMINAL)}}

    @app.get("/claims/{claim_id}")
    def get_claim(claim_id: str):
        return load(claim_id)

    @app.post("/claims/{claim_id}/documents", status_code=201)
    def add_document(claim_id: str, doc: DocIn, who: Actor = Depends(actor)):  # FR-03
        claim = load(claim_id)
        if claim.status not in (Status.DRAFT, Status.READY):
            raise TransitionError("documents can only be added before approval")
        claim.documents.append(Document(doc_type=doc.doc_type, filename=doc.filename, uploaded_by=who.user))
        if claim.status == Status.READY:  # new evidence means the draft must be re-checked
            move(claim, Status.DRAFT)
        repo.save(claim)
        log(claim_id, who.user, "document_added", f"{doc.doc_type.value}: {doc.filename}")
        return claim

    @app.get("/document-types")
    def document_types():
        return ALLOWED

    @app.post("/claims/{claim_id}/upload", status_code=201)
    async def upload(claim_id: str, doc_type: DocType, filename: str, request: Request,
                     who: Actor = Depends(actor)):  # FR-03: the request body is the file itself
        content = bytearray()
        async for chunk in request.stream():
            content += chunk
            if len(content) > MAX_BYTES:
                break
        name = filename.replace("\\", "/").rsplit("/", 1)[-1]
        problem = check_file(doc_type, name, bytes(content))
        if problem:
            raise HTTPException(422, problem)
        claim = add_document(claim_id, DocIn(doc_type=doc_type, filename=name), who)
        repo.save_file(claim_id, claim.documents[-1].id, bytes(content))
        return claim

    @app.get("/claims/{claim_id}/documents/{doc_id}")
    def download(claim_id: str, doc_id: str):
        doc = next((d for d in load(claim_id).documents if d.id == doc_id), None)
        content = repo.get_file(claim_id, doc_id)
        if doc is None or content is None:
            raise HTTPException(404, "file not found")
        return Response(content, media_type="application/octet-stream", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc.filename)}",
            "X-Content-Type-Options": "nosniff"})

    @app.post("/claims/{claim_id}/analyze")
    def analyze(claim_id: str, who: Actor = Depends(actor)):  # FR-04..FR-08
        require(who.role, Role.SPECIALIST, Role.MANAGER)
        claim = load(claim_id)
        if claim.status not in (Status.DRAFT, Status.READY):
            raise TransitionError("only Draft or Ready claims can be analyzed")
        if getattr(claim.incident, rules.get(claim.incident.carrier_id).count_from) is None:
            raise TransitionError("this carrier now needs a ship date, which this claim does not have")
        claim.status = Status.DRAFT
        result = orch.run(claim, lambda a, act, d: log(claim_id, a, act, d), today=clock())
        repo.save(claim)
        return {"claim": claim, "steps": [s.__dict__ for s in result.steps]}

    @app.post("/claims/{claim_id}/approve")
    def approve(claim_id: str, body: ReviewIn, who: Actor = Depends(actor)):  # FR-09
        claim = load(claim_id)
        check_approver(claim, who.role)
        move(claim, Status.APPROVED)
        claim.approved_by, claim.review_comment = who.user, body.comment
        repo.save(claim)
        log(claim_id, who.user, "approved", body.comment)
        return claim

    @app.post("/claims/{claim_id}/reject")
    def reject(claim_id: str, body: ReviewIn, who: Actor = Depends(actor)):
        require(who.role, Role.SPECIALIST, Role.MANAGER)
        claim = load(claim_id)
        move(claim, Status.DRAFT)
        claim.review_comment = body.comment
        repo.save(claim)
        log(claim_id, who.user, "rejected", body.comment)
        return claim

    @app.post("/claims/{claim_id}/file")
    def file_claim(claim_id: str, body: FileIn, who: Actor = Depends(actor)):  # FR-10, FR-11
        require(who.role, Role.SPECIALIST, Role.MANAGER)
        claim = load(claim_id)
        earliest = claim.deadline.earliest_filing if claim.deadline else None
        if earliest and body.filed_date < earliest:
            raise TransitionError(f"this loss claim cannot be filed before {earliest.isoformat()}")
        move(claim, Status.FILED)
        claim.carrier_claim_number, claim.filed_date = body.carrier_claim_number, body.filed_date
        claim.ack_due, claim.disposition_due = response_dates(body.filed_date)
        repo.save(claim)
        log(claim_id, who.user, "filed", f"carrier claim #{body.carrier_claim_number}")
        return claim

    @app.post("/claims/{claim_id}/carrier-response")
    def carrier_response(claim_id: str, body: ResponseIn, who: Actor = Depends(actor)):
        require(who.role, Role.SPECIALIST, Role.MANAGER)
        claim = load(claim_id)
        if body.event not in CARRIER_EVENTS:  # otherwise this route could skip approval checks
            raise TransitionError(f"{body.event.value} is not a carrier response")
        move(claim, body.event)
        if body.event in (Status.PAID, Status.SETTLED):
            claim.recovered_amount = money(body.amount)
        repo.save(claim)
        log(claim_id, who.user, "carrier_response", f"{body.event.value} {money(body.amount)}")
        return claim

    @app.delete("/claims/{claim_id}")
    def delete_claim(claim_id: str, who: Actor = Depends(actor)):
        require(who.role, Role.SPECIALIST, Role.MANAGER)
        claim = load(claim_id)
        if claim.status not in (Status.DRAFT, Status.READY):
            raise TransitionError("only Draft or Ready for review claims can be deleted")
        repo.delete(claim_id)
        log(claim_id, who.user, "deleted", f"was {claim.status.value}")
        return {"deleted": claim_id}

    @app.get("/claims/{claim_id}/audit")
    def audit(claim_id: str):  # FR-13 (read-only: no edit endpoint exists, NFR-04)
        load(claim_id)
        return repo.audit(claim_id)

    @app.get("/claims/{claim_id}/export")
    def export_claim(claim_id: str, format: str = "json"):  # FR-14
        claim = load(claim_id)
        if format == "zip":
            return Response(export.to_zip(claim, lambda doc_id: repo.get_file(claim_id, doc_id)),
                            media_type="application/zip",
                            headers={"Content-Disposition": f'attachment; filename="{claim.id}.zip"'})
        if format == "md":
            return PlainTextResponse(export.to_markdown(claim), media_type="text/markdown")
        return PlainTextResponse(export.to_json(claim), media_type="application/json")

    return app


app = create_app()
