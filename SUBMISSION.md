# Submission

- Name: Tareq Aziz Uday
- Submission date (YYYY-MM-DD): 2026-12-13
- Hours actually spent: ~5 hours
- Repository / how to run it: See `README.md`. Run `python run.py`. Screenshots + demo video + batch proof: `backend/demo/`.

## 1. Understanding the request

**What the client described:**  
Staff type supplier invoices into the accounting system by hand. Month-end is overtime. A typo almost caused a double payment. They want AI to read invoices and post them through the existing API.

**The real problem I set out to solve:**  
Blind auto-posting is unsafe. AI can misread a date, a discount sign, or a bank note. The real need is: **post safe invoices automatically, and hold risky ones for a person.**

So I built a small intake system that:

1. Lets clean invoices register on their own
2. Blocks duplicates
3. Sends risk / mismatch cases to a review screen with the original file beside the extracted data

## 2. What you would have asked the client

| What you wanted to ask | The assumption you made | Why |
|---|---|---|
| If the printed total is ¥1 off our tax rule (`invoice_09`), should we change it or ask the supplier? | Never change the billed total automatically. Hold for human review. | Changing supplier totals breaks reconciliation and tax audit trails. |
| How should handwritten bank-account changes (`invoice_08`) be handled? | Always force human review, even if math is correct. | Handwritten bank edits are a common fraud risk. Someone must confirm with the supplier. |
| What if the supplier is not in the partner master (`invoice_10`)? | Block posting. Keep it in the review queue until master data is added. | Auto-creating or guessing partners can post to the wrong vendor. |
| Can near-duplicates happen (same supplier/date/total, different number)? | Block exact duplicates. Warn on same supplier + date + total. | Matches the CEO’s double-pay concern beyond the API’s exact key check. |
| Rough monthly volume and peak load? | Design for ~1,000 / month with a month-end spike. | Helps size cost, latency, and review workload without over-building. |
| Must originals be archived long-term? | Keep local previews for this prototype; full legal archive later. | Needed for Japan production, but not for an 8-hour working demo. |

## 3. Scoping decisions

**What you built**

- Read PDF / JPG samples (`backend/invoices/`) and turn pages into images
- Extract fields with OpenAI GPT-4o
- Check results in Python (7 rules) before posting
- Auto-register clean invoices; block duplicates; hold exceptions
- Simple web UI: intake queue + full-page review
- One command start: `python run.py`
- Demo proof in `backend/demo/` (screenshots, `04-demo-walkthrough.mp4`, live batch summary)

**What you left out, and why**

- Email / folder watch — CEO asked to see something working first with the 12 files
- Login / multi-user permissions — not needed for a first prototype
- Heavy frontend / Docker — would slow a one-command demo
- Auto-create new suppliers — API cannot create partners, and it would be unsafe anyway

## 4. Design and technology choices

**End-to-end flow:**

1. **Ingest** — turn each page into an image (`pypdfium2` + `pypdf`)
2. **Extract** — GPT-4o returns structured JSON (supplier, dates, lines, totals, risk flags)
3. **Verify** — Python runs 7 checks against live partners, tax codes, and existing invoices
4. **Route**
   - Pass → post to accounting API (`AUTO_REGISTERED`)
   - Duplicate → block (`DUPLICATE_BLOCKED`)
   - Risk / fail → queue for review (`NEEDS_REVIEW`)
5. **Review UI** — original on the left, editable fields on the right; Approve & Register or Reject

**What I chose, and what I decided against:**

- **Python + FastAPI + SQLite** — same language as the given accounting API; one command starts both services
- **GPT-4o for reading** — layouts vary, stamps and handwriting need vision, not brittle OCR + regex
- **Python for decisions** — partner match, tax math, duplicates, and risk are not left to the model
- `**pypdfium2**` — no extra OS install (unlike Poppler-based tools)
- **Exact partner match (tax ID → name → alias)** — never let the model invent a partner code

## 5. How you used AI, and how you checked it

**What you delegated to AI**

- **In the product:** only reading the document (Japanese text, tables, stamps, handwriting signals)
- **While building:** help with boilerplate UI/API code; I still designed the checks, reviewed all 12 samples, and set the trust boundaries myself

**How you verified the output**  
Before any `POST /invoices`, Python checks:

1. Partner exists in the master list
2. Dates are valid (including Japanese era dates)
3. Line math is correct (including `△` discounts)
4. Tax / totals match the API’s floor-tax rule
5. Not a duplicate
6. No handwriting / bank-change risk
7. Confidence / scan quality is good enough

**A case where the AI got it wrong**

1. **Era dates (**`invoice_11`**):** models sometimes convert `令和8年` one year wrong. I keep the raw date and convert it in Python to `2026-02-05`.
2. **Discount sign (**`invoice_12`**):** models sometimes drop `△` and treat `30,000` as positive. Python checks the raw text and holds or retries before posting.

## 6. Integrating with the accounting system

I treat the mock API as fixed:

- Load partners and tax codes live (no hardcoding)
- Send dates as `YYYY-MM-DD` and amounts as whole JPY integers
- Map 8% / 10% to `T08` / `T10`
- Catch failures early in my verifier so bad invoices go to review instead of silent failure

| Invoice | Result | How you handled it |
|---|---|---|
| `invoice_01.pdf` | `AUTO_REGISTERED` | Clean PDF. All checks passed. Posted. |
| `invoice_02.pdf` | `AUTO_REGISTERED` | 2 pages, 26 lines. All lines checked. Posted. |
| `invoice_03.pdf` | `AUTO_REGISTERED` | Mixed 8% / 10% tax. Floor tax matched API. Posted. |
| `invoice_04.jpg` | `AUTO_REGISTERED` | Skewed scan + stamp. Stamp ignored as issue date. Posted. |
| `invoice_05.jpg` | `AUTO_REGISTERED` | Scan with lump-sum lines. Posted. |
| `invoice_06.jpg` | `AUTO_REGISTERED` | Alias name matched via tax ID / alias list. Posted. |
| `invoice_07.jpg` | `DUPLICATE_BLOCKED` | Same as `invoice_01`. Blocked before second post. |
| `invoice_08.jpg` | `NEEDS_REVIEW` | Math OK, but handwritten bank change. Held for human. |
| `invoice_09.pdf` | `DUPLICATE_BLOCKED` | Live batch found the number already posted (`backend/demo/batch_summary.json`). Fresh run with ¥1 print mismatch would go to review instead. |
| `invoice_10.jpg` | `NEEDS_REVIEW` | Supplier not in partner master. Held. |
| `invoice_11.jpg` | `AUTO_REGISTERED` | Japanese era dates converted in Python. Posted. |
| `invoice_12.jpg` | `AUTO_REGISTERED` | `△ 30,000` treated as negative. Posted. |

## 7. Cost, limits, and risk in production

- **Cost per invoice:** about **$0.01–$0.03** (mostly GPT-4o). Live 12-invoice batch: **$0.166** total → **~$0.014 / invoice** (`backend/demo/batch_summary.json`)
- **Monthly cost at 1,000 invoices:** about **$14–$30** for the model, plus normal hosting
- **Processing time per invoice:** about **3–8 seconds** (live average ~**4.4s**)
- **Where this breaks first:**
  1. Month-end burst + one-by-one API calls (need a background queue)
  2. Very long multi-page invoices (need page-by-page extraction)
  3. SQLite under many concurrent reviewers (move to Postgres later)
- **How you would find incorrect posts:**
  1. Reconcile daily totals vs supplier statements
  2. Watch review rate / edit rate for sudden jumps
  3. Spot-check a sample of auto-registered invoices (especially large amounts)

## 8. What you would do with another 8 hours

1. **Background queue + inbox / folder intake**

   Month-end volume is the first real pain. Process invoices in the background with retries, instead of one long browser request. Highest business impact first.
2. **A small accuracy checklist on the 12 samples**

   Save expected answers and compare after any prompt/model change. Protects quality before we scale or swap models.
3. **Simple approval rules by amount**

   Example: auto-post under ¥300,000; larger amounts need a person. Useful next, after intake is stable and quality is measurable.
