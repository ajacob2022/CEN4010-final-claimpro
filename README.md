# CLaiMpro

**A helper that prepares damaged, lost or short shipment claims.**

Class project (CEN 4010). The companies (SHIP'N, Gulfstream Freight Lines,
ParcelJet Express) are made up, and their carrier rules are examples only. Rules for FedEx,
USPS and Old Dominion are simplified from published terms (see below).

---

## The problem

A warehouse company (a "3PL") ships goods for other brands. Sometimes a carrier damages or
loses them. To get money back, someone has to file a claim, and that is easy to get wrong:

| What goes wrong | Why it hurts |
| --- | --- |
| The filing deadline is missed | No money back |
| A document is missing (photos, invoice, etc.) | The claim stalls or is denied |
| The dollar amount is wrong | Underpaid, or the carrier disputes it |
| Each carrier has different rules | People forget which rule applies |
| Writing the claim letter takes time | Claims pile up |

## The solution

You enter what happened. CLaiMpro then:

1. **Checks** which documents are still missing
2. **Calculates** the filing deadline and warns you when it is close
3. **Calculates** how much to claim
4. **Writes** the claim letter (with AI, or with a built-in template)
5. **Double-checks** the letter
6. **Waits for a person** to approve it

> **The key idea:** code does the math, AI only writes the words, and a person makes the decision.

CLaiMpro does not send anything to the carrier. You file the claim yourself, then record it here.

---

## The design

### The big picture

```
 Web page / API
       |
       v
 Orchestrator  ---- reads ---->  Carrier rules (JSON files)
       |
       |  runs six "agents" in order
       v
 Intake -> Evidence -> Deadline -> Valuation -> Drafting -> Guardrail
       |
       v
 Database (claims + history log)
```

An "agent" here is just a small step with one job. Only **Drafting** can use AI.

| Agent | Its one question |
| --- | --- |
| Intake | Does the shipping type match this carrier? |
| Evidence | Which documents are missing? |
| Deadline | How many days are left? |
| Valuation | How much can we claim? |
| Drafting | What should the letter say? |
| Guardrail | Is the letter accurate? |

### The life of a claim

```
Draft -> Ready for review -> Approved -> Filed -> Acknowledged -> Paid / Settled / Denied
  ^             |
  +-- sent back-+
```

(A filed claim can also go straight to Paid, Settled or Denied.)

A claim only becomes **Ready for review** when all required documents are attached, the
deadline has not passed, and the letter passes its checks.

### Who can do what

| Action | Associate | Specialist | Manager |
| --- | :---: | :---: | :---: |
| Report a problem, attach documents | Yes | Yes | Yes |
| Analyze, send back, file, record the reply | No | Yes | Yes |
| Delete a Draft or Ready for review claim | No | Yes | Yes |
| Edit carrier rules (**Carrier options** button) | No | No | Yes |
| Approve a claim up to $5,000 | No | Yes | Yes |
| Approve a claim over $5,000 | No | No | Yes |

### The carrier rules

Each carrier is one file in `claimpro/rule_packs/`. To add a carrier, add a file. No code changes.

| | Gulfstream (freight truck) | ParcelJet (parcel) |
| --- | --- | --- |
| Time to file | 9 months | 60 days |
| Shipping cost refunded? | Yes | No |
| Most the carrier pays | $25 per pound | Declared value ($100 if none) |

Real carriers (checked 2026-12-06; confirm against your own contract before filing):

| | FedEx (US package) | USPS (Priority / Ground Advantage) | Old Dominion (LTL) |
| --- | --- | --- | --- |
| Time to file | 60 days from shipping; loss 9 months | 60 days from mailing; loss: wait 15 days | 9 months from delivery |
| Shipping cost refunded? | Not claimed (unverified) | Loss only | Not claimed (unverified) |
| Most the carrier pays | Declared value ($100 if none) | Insured value ($100 if none) | $5/lb, up to $50,000 (new goods) |

Each file's `notes` field lists what it does not cover. UPS is not included.

### How the AI is kept safe

- It receives amounts that are **already calculated**.
- Emails and phone numbers are **removed** from the notes before sending.
- Its letter is **checked**: right amount, no unexpected dollar figures, shipment number and
  every item code present, no documents mentioned that were not attached.
- It gets **two tries**. If both fail, or there is no AI at all, a **template** writes the letter.

---

## Example

Six lamps are crushed on a Gulfstream truck.

```
Lamps:      6 x $84.50        = $507.00
Shipping:                     + $142.00
Total:                        = $649.00
Carrier limit: 54 lb x $25    = $1,350.00   (not reached)
Amount to claim:                $649.00
```

Required documents: bill of lading, proof of delivery, invoice, photos.

---

## Run it

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn claimpro.api:app --reload
```

Open http://127.0.0.1:8000

**Try it:**

1. Click **Create claim** (the form is already filled in).
2. Upload a file for `bol`, `pod`, `commercial_invoice` and `photos`.
3. Click **Run AI pipeline**.
4. Read the letter, then click **Approve**.

Use the filters above the claims list to narrow it by status, carrier or claim type, or to sort it.

**Turn on AI writing (optional):** set `ANTHROPIC_API_KEY`. Set `CLAIMPRO_MODEL` to change the
model. Without a key the template is used and everything still works.

**API docs:** http://127.0.0.1:8000/docs. Send `X-User` and `X-Role`
(`Associate`, `Specialist`, `Manager`) headers.

## Example package

`example_package/` has sample files to upload while trying the app. They match the lamp example
(`BOL-48213`, 6 of 24 lamps broken). The PDFs are fictional.

| File | Upload it as |
| --- | --- |
| `bol.pdf` | `bol` |
| `pod.pdf` | `pod` |
| `commercial_invoice.pdf` | `commercial_invoice` |
| `LAMP-220_pack_n_pic.jpg` | `photos` |
| `inspection_report.pdf` | `inspection_report` (optional) |
| `packing_list.pdf` | `packing_list` (needed for shortage claims) |

The photo shows the packed box, not damage. Its shipping labels are blacked out.

## Test it

```bash
pytest --cov=claimpro            # 75 tests
python tools/pm_agents.py        # updates the sprint plan, traceability and status reports in docs/
```

GitHub Actions (`.github/workflows/ci.yml`) runs both, and requires at least 80% test coverage.

---

## What is in each file

| File | What it does |
| --- | --- |
| `claimpro/api.py` | The web server |
| `claimpro/static/index.html` | The web page |
| `claimpro/agents.py` | The six steps and the orchestrator |
| `claimpro/services.py` | Missing documents, deadline and money math |
| `claimpro/rules.py`, `rule_packs/` | Carrier rules |
| `claimpro/llm.py` | Talks to the AI; template letter |
| `claimpro/guardrails.py` | Checks the letter |
| `claimpro/lifecycle.py` | Claim stages and permissions |
| `claimpro/models.py` | The shape of the data |
| `claimpro/repository.py` | Saves claims and a history log that cannot be edited |
| `claimpro/uploads.py` | Which file types each document accepts |
| `claimpro/export.py` | Downloads a claim packet (ZIP with the summary, letter and uploaded files) |
| `tools/pm_agents.py` | Project planning and progress reports |
| `tests/` | Automated tests |
| `example_package/` | Sample documents to upload |

## Limits of this prototype

- **Data is lost on restart.** The database lives in memory.
- **No real login.** Anyone can claim any name or role.
- **Uploaded files are lost on restart**, like the claims. Their contents are not read or scanned.
- **The web page is basic.** One item per claim, and no declared value field. Recording the
  carrier's reply is done through the API.
