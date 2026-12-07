"""Integration tests through the REST API, plus user-story acceptance tests."""
import io
import json
import shutil
import statistics
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from claimpro.api import create_app
from claimpro.rules import PACK_DIR, RuleRegistry
from conftest import ASSOC, MGR, SPEC, TODAY, EchoLLM, incident_json

DOCS = ["bol", "pod", "commercial_invoice", "photos"]


def new_claim(c, headers=SPEC, docs=DOCS, **over):
    r = c.post("/claims", json=incident_json(**over), headers=headers)
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    for d in docs:
        assert c.post(f"/claims/{cid}/documents", json={"doc_type": d, "filename": f"{d}.pdf"},
                      headers=headers).status_code == 201
    return cid


# ---------- integration ----------
@pytest.mark.req("FR-01", "FR-03", "FR-07", "FR-09", "FR-10", "FR-11", "FR-13")
def test_end_to_end_claim_flow(api_factory):
    """Create, attach, analyze, approve, file, acknowledge, pay: every step audited."""
    c, _ = api_factory(EchoLLM())
    cid = new_claim(c)
    a = c.post(f"/claims/{cid}/analyze", headers=SPEC).json()
    assert a["claim"]["status"] == "Ready for review" and len(a["steps"]) == 6
    assert c.post(f"/claims/{cid}/approve", json={"comment": "ok"}, headers=SPEC).json()["status"] == "Approved"
    f = c.post(f"/claims/{cid}/file", json={"carrier_claim_number": "GS-7731", "filed_date": "2026-12-01"},
               headers=SPEC).json()
    assert f["status"] == "Filed" and f["ack_due"] == "2026-12-31" and f["disposition_due"] == "2027-03-31"
    c.post(f"/claims/{cid}/carrier-response", json={"event": "Acknowledged"}, headers=SPEC)
    p = c.post(f"/claims/{cid}/carrier-response", json={"event": "Paid", "amount": "649.00"}, headers=SPEC).json()
    assert p["status"] == "Paid" and p["recovered_amount"] == "649.00"
    actions = [e["action"] for e in c.get(f"/claims/{cid}/audit").json()]
    for expected in ["created", "document_added", "step", "status", "approved", "filed", "carrier_response"]:
        assert expected in actions


@pytest.mark.req("FR-02")
def test_api_rejects_bad_intake(api_factory):
    """Unknown carrier, wrong mode and invalid fields return 422."""
    c, _ = api_factory()
    assert c.post("/claims", json=incident_json(carrier_id="nope"), headers=SPEC).status_code == 422
    bad_mode = incident_json()
    bad_mode["mode"] = "PARCEL"
    assert c.post("/claims", json=bad_mode, headers=SPEC).status_code == 422
    bad = incident_json()
    bad["items"][0]["quantity_affected"] = -2
    assert c.post("/claims", json=bad, headers=SPEC).status_code == 422


@pytest.mark.req("FR-09", "FR-10")
def test_cannot_file_without_approval(api_factory):
    """Filing a Ready claim that was never approved returns 409."""
    c, _ = api_factory()
    cid = new_claim(c)
    c.post(f"/claims/{cid}/analyze", headers=SPEC)
    r = c.post(f"/claims/{cid}/file", json={"carrier_claim_number": "X", "filed_date": "2026-12-01"}, headers=SPEC)
    assert r.status_code == 409


@pytest.mark.req("FR-03", "FR-08")
def test_new_document_sends_ready_claim_back_to_draft(api_factory):
    """Adding evidence after analysis forces a re-check before approval."""
    c, _ = api_factory()
    cid = new_claim(c)
    c.post(f"/claims/{cid}/analyze", headers=SPEC)
    r = c.post(f"/claims/{cid}/documents", json={"doc_type": "inspection_report", "filename": "i.pdf"}, headers=SPEC)
    assert r.json()["status"] == "Draft"


@pytest.mark.req("FR-12")
def test_list_sorted_by_deadline_with_totals(api_factory):
    """The parcel claim (60-day window) lists before the LTL claim; totals add up."""
    c, _ = api_factory()
    ltl = new_claim(c)
    parcel = new_claim(c, carrier_id="parceljet", mode="PARCEL", docs=["commercial_invoice", "photos"],
                       declared_value="300")
    for cid in (ltl, parcel):
        c.post(f"/claims/{cid}/analyze", headers=SPEC)
    body = c.get("/claims").json()
    assert [x["id"] for x in body["claims"]] == [parcel, ltl]
    assert body["totals"] == {"claimed": "949.00", "recovered": "0.00", "open": 2}


@pytest.mark.req("FR-14")
def test_export_json_and_markdown(api_factory):
    """Export returns valid JSON and a Markdown packet with the checklist and letter."""
    c, _ = api_factory()
    cid = new_claim(c)
    c.post(f"/claims/{cid}/analyze", headers=SPEC)
    assert json.loads(c.get(f"/claims/{cid}/export").text)["id"] == cid
    md = c.get(f"/claims/{cid}/export?format=md").text
    assert "- [x] Bill of lading" in md and "Amount claimed: $649.00" in md and "## Claim letter" in md


@pytest.mark.req("NFR-04")
def test_api_has_no_audit_edit_routes(api_factory):
    """No PUT, PATCH or DELETE route exists for the audit log."""
    c, _ = api_factory()
    cid = new_claim(c)
    for method in ("put", "patch", "delete"):
        assert getattr(c, method)(f"/claims/{cid}/audit").status_code == 405


@pytest.mark.req("NFR-03")
def test_associate_cannot_run_pipeline(api_factory):
    """Associates may report incidents but not analyze or approve."""
    c, _ = api_factory()
    cid = new_claim(c, headers=ASSOC)
    assert c.post(f"/claims/{cid}/analyze", headers=ASSOC).status_code == 403


# ---------- acceptance: user stories (section 2.3) ----------
@pytest.mark.req("US-1")
def test_us1_associate_reports_with_photo(api_factory):
    """US-1: an associate's incident with a photo appears in the specialist's queue."""
    c, _ = api_factory()
    cid = new_claim(c, headers=ASSOC, docs=["photos"])
    assert cid in [x["id"] for x in c.get("/claims", headers=SPEC).json()["claims"]]


@pytest.mark.req("US-2")
def test_us2_missing_documents_named(api_factory):
    """US-2: the checklist names each missing document."""
    c, _ = api_factory()
    cid = new_claim(c, docs=["bol"])
    cl = c.post(f"/claims/{cid}/analyze", headers=SPEC).json()["claim"]["checklist"]
    assert cl["missing"] == ["pod", "commercial_invoice", "photos"]


@pytest.mark.req("US-3")
def test_us3_draft_matches_valuation(api_factory):
    """US-3: the drafted letter shows the computed amount to the cent and passes guardrails."""
    c, _ = api_factory(EchoLLM())
    cid = new_claim(c)
    claim = c.post(f"/claims/{cid}/analyze", headers=SPEC).json()["claim"]
    assert "$649.00" in claim["draft"]["letter"] and claim["draft"]["guardrail_passed"]


@pytest.mark.req("US-4")
def test_us4_high_value_routed_to_manager(api_factory):
    """US-4: a Specialist gets 403 on a $6,760 claim; the Manager approves it."""
    c, _ = api_factory()
    cid = new_claim(c, items=[{"sku": "TV-65", "quantity_affected": 8, "unit_cost": "827.25",
                               "unit_weight_lb": "60"}])
    c.post(f"/claims/{cid}/analyze", headers=SPEC)
    assert c.post(f"/claims/{cid}/approve", json={}, headers=SPEC).status_code == 403
    assert c.post(f"/claims/{cid}/approve", json={}, headers=MGR).json()["approved_by"] == "dev"


@pytest.mark.req("US-5")
def test_us5_critical_claims_first(api_factory):
    """US-5: a claim 5 days from its deadline lists ahead of one with months left."""
    c, _ = api_factory()
    safe = new_claim(c)
    urgent = new_claim(c, carrier_id="parceljet", mode="PARCEL", docs=["commercial_invoice", "photos"],
                       delivery_date="2026-10-05")
    for cid in (safe, urgent):
        c.post(f"/claims/{cid}/analyze", headers=SPEC)
    first = c.get("/claims").json()["claims"][0]
    assert first["id"] == urgent and first["deadline"]["level"] == "Critical"


@pytest.mark.req("FR-09")
def test_carrier_response_cannot_approve(api_factory):
    """The carrier-response route cannot be used to approve a claim."""
    c, _ = api_factory()
    cid = new_claim(c)
    c.post(f"/claims/{cid}/analyze", headers=SPEC)
    r = c.post(f"/claims/{cid}/carrier-response", json={"event": "Approved"}, headers=SPEC)
    assert r.status_code == 409


@pytest.mark.req("FR-10", "NFR-04")
def test_delete_only_draft_or_ready(api_factory):
    """Draft and Ready claims can be deleted; later stages and Associates cannot; history is kept."""
    c, repo = api_factory()
    draft, ready, approved = new_claim(c), new_claim(c), new_claim(c)
    for cid in (ready, approved):
        c.post(f"/claims/{cid}/analyze", headers=SPEC)
    c.post(f"/claims/{approved}/approve", json={}, headers=SPEC)
    assert c.delete(f"/claims/{draft}", headers=ASSOC).status_code == 403
    assert c.delete(f"/claims/{approved}", headers=SPEC).status_code == 409
    for cid, headers in ((draft, SPEC), (ready, MGR)):
        assert c.delete(f"/claims/{cid}", headers=headers).status_code == 200
        assert c.get(f"/claims/{cid}").status_code == 404
        assert repo.audit(cid)[-1].action == "deleted"


@pytest.mark.req("NFR-05")
def test_manager_edits_carrier_rules(tmp_path):
    """A Manager's rule change is saved to file and used; Ready claims return to Draft."""
    shutil.copytree(PACK_DIR, tmp_path, dirs_exist_ok=True)
    app = create_app(rules=RuleRegistry(tmp_path), client=None, clock=lambda: TODAY)
    c = TestClient(app)
    cid = new_claim(c)
    c.post(f"/claims/{cid}/analyze", headers=SPEC)
    pack = next(p for p in c.get("/carriers/rules").json() if p["carrier_id"] == "gulfstream-ltl")
    pack["liability"]["limit_per_lb"] = "10.00"
    url = "/carriers/gulfstream-ltl/rules"
    assert c.put(url, json=pack, headers=SPEC).status_code == 403
    assert c.put(url, json={**pack, "mode": "PARCEL"}, headers=MGR).status_code == 422
    assert c.put(url, json={**pack, "filing_window": {}}, headers=MGR).status_code == 422
    assert c.put(url, json=pack, headers=MGR).status_code == 200
    assert str(RuleRegistry(tmp_path).get("gulfstream-ltl").liability.limit_per_lb) == "10.00"
    assert c.get(f"/claims/{cid}").json()["status"] == "Draft"
    again = c.post(f"/claims/{cid}/analyze", headers=SPEC).json()["claim"]
    assert again["valuation"]["claimed_amount"] == "540.00"


@pytest.mark.req("FR-03")
def test_upload_checks_file_type_and_stores_file(api_factory):
    """Each document accepts only its own file types; the file can be downloaded again."""
    c, _ = api_factory()
    cid = new_claim(c, docs=[])
    pdf, png = b"%PDF-1.4 test", b"\x89PNG\r\n\x1a\n test"

    def send(doc_type, name, body):
        return c.post(f"/claims/{cid}/upload", params={"doc_type": doc_type, "filename": name},
                      content=body, headers=SPEC)

    assert send("photos", "a.pdf", pdf).status_code == 422      # wrong type for photos
    assert send("photos", "a.png", pdf).status_code == 422      # renamed file
    assert send("bol", "empty.pdf", b"").status_code == 422
    assert send("photos", "dent.PNG", png).status_code == 201
    doc = send("bol", "my bill.pdf", pdf).json()["documents"][-1]
    assert doc["filename"] == "my bill.pdf"
    assert c.get(f"/claims/{cid}/documents/{doc['id']}").content == pdf


@pytest.mark.req("FR-14")
def test_export_zip_holds_uploaded_files(api_factory):
    """The ZIP packet contains the summary and each uploaded file, even with equal names."""
    c, _ = api_factory()
    cid = new_claim(c, docs=["photos"])  # name recorded without a file
    pdf = b"%PDF-1.4 test"
    for doc_type in ("bol", "pod"):
        c.post(f"/claims/{cid}/upload", params={"doc_type": doc_type, "filename": "scan.pdf"},
               content=pdf, headers=SPEC)
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/claims/{cid}/export?format=zip").content))
    assert sorted(z.namelist()) == ["claim_packet.md", "documents/02_bol_scan.pdf", "documents/03_pod_scan.pdf"]
    assert z.read("documents/02_bol_scan.pdf") == pdf
    assert "(no file uploaded)" in z.read("claim_packet.md").decode()


# ---------- performance ----------
@pytest.mark.req("NFR-01")
def test_api_p95_under_500ms_and_pipeline_under_2s(api_factory):
    """50 GET requests have p95 < 500 ms; a full template pipeline run is < 2 s."""
    c, _ = api_factory()
    cid = new_claim(c)
    t0 = time.perf_counter()
    c.post(f"/claims/{cid}/analyze", headers=SPEC)
    pipeline_s = time.perf_counter() - t0
    times = []
    for _ in range(50):
        t = time.perf_counter()
        c.get(f"/claims/{cid}")
        times.append((time.perf_counter() - t) * 1000)
    p95 = statistics.quantiles(times, n=20)[18]
    print(f"\nPERF pipeline={pipeline_s*1000:.1f}ms get_p95={p95:.1f}ms")
    assert pipeline_s < 2 and p95 < 500


def test_ui_served(api_factory):
    """The single-page UI loads at /."""
    c, _ = api_factory()
    assert "CLaiMpro" in c.get("/").text
