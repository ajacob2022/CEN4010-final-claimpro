"""Claim packet export (FR-14)."""
from __future__ import annotations

import io
import zipfile
from typing import Callable, Optional

from .models import DOC_LABELS, Claim
from .services import fmt_usd


def to_json(claim: Claim) -> str:
    return claim.model_dump_json(indent=2)


def to_markdown(claim: Claim) -> str:
    inc = claim.incident
    out = [f"# Claim packet {claim.id}", "",
           f"- Shipment: {inc.shipment_ref}", f"- Carrier: {inc.carrier_id}",
           f"- Type: {inc.claim_type.value}", f"- Status: {claim.status.value}"]
    if claim.deadline:
        out.append(f"- File by: {claim.deadline.filing_deadline} ({claim.deadline.level})")
    if claim.valuation:
        out.append(f"- Amount claimed: {fmt_usd(claim.valuation.claimed_amount)}")
    if claim.checklist:
        out += ["", "## Evidence checklist"]
        for d in claim.checklist.required:
            mark = "x" if d in claim.checklist.present else " "
            out.append(f"- [{mark}] {DOC_LABELS[d]}")
    if claim.draft:
        out += ["", f"## Claim letter ({claim.draft.source})", "", "```", claim.draft.letter, "```"]
    return "\n".join(out) + "\n"


def to_zip(claim: Claim, get_file: Callable[[str], Optional[bytes]]) -> bytes:
    """The packet plus every uploaded file, numbered so equal names do not collide."""
    buffer = io.BytesIO()
    listing = ["", "## Attached files", ""]
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for n, doc in enumerate(claim.documents, 1):
            content = get_file(doc.id)
            if content is None:
                listing.append(f"- {DOC_LABELS[doc.doc_type]}: {doc.filename} (no file uploaded)")
                continue
            safe = "".join("_" if ch in '<>:"/|?*' + chr(92) or ord(ch) < 32 else ch for ch in doc.filename)
            name = f"documents/{n:02d}_{doc.doc_type.value}_{safe}"
            z.writestr(name, content)
            listing.append(f"- {DOC_LABELS[doc.doc_type]}: {name}")
        if not claim.documents:
            listing.append("- None")
        z.writestr("claim_packet.md", to_markdown(claim) + "\n".join(listing) + "\n")
    return buffer.getvalue()
