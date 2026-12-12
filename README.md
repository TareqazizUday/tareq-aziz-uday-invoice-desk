# Invoice Desk

A working demo that reads Japanese supplier invoices (PDF / JPG), checks the data with Python rules, then either posts them to the accounting system or holds them for a human.

**Core idea:** AI only reads the document. Python decides partner match, math, tax, duplicates, and risk — before anything is posted.

Take-home write-up: [`SUBMISSION.md`](SUBMISSION.md)

---

## 1. Quick start

### What you need

- Python **3.9+**
- An [OpenAI API key](https://platform.openai.com/api-keys)

### Setup

```bash
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Open `.env` and set:

```text
OPENAI_API_KEY=your-key-here
```

### Run (one command)

```bash
python run.py
```

This starts:

| Service | URL | Role |
|---|---|---|
| Accounting API | http://localhost:8080 | Mock accounting system (do not change) |
| Invoice Desk | http://localhost:8000 | Web app + intake pipeline |

Then open **http://localhost:8000** → **Intake queue** → **Process 12 Sample Invoices**.

### Batch mode (no browser)

```bash
python run.py --batch --reset
```

Prints a summary and writes [`backend/demo/batch_summary.json`](backend/demo/batch_summary.json).

---

## 2. How the system works

```mermaid
flowchart TD
  A["PDF / JPG invoice"] --> B["1. Ingest<br/>Turn pages into images"]
  B --> C["2. Extract<br/>OpenAI GPT-4o → structured fields"]
  C --> D["3. Verify in Python<br/>7 checks: partner, dates, line math,<br/>tax, duplicate, handwriting, confidence"]

  D -->|All checks pass| E["Auto-Registered<br/>POST to accounting API"]
  D -->|Same invoice already exists| F["Duplicate blocked<br/>Do not post again"]
  D -->|Risk or mismatch| G["Needs Review<br/>Saved in local queue"]
  G --> H["Review UI<br/>Approve & post, or Reject"]
```

---

## 3. What gets checked

Before posting, every invoice goes through these Python checks:

| Check | Purpose |
|---|---|
| Partner | Match supplier to the accounting partner list |
| Dates | Convert Japanese era dates; ensure due ≥ issue |
| Line math | Quantity × price = amount (including `△` discounts) |
| Tax & totals | Same floor-tax rules as the accounting API |
| Duplicate | Block the same partner + invoice number |
| Handwriting / risk | Hold bank-detail edits and similar risks |
| Confidence | Hold low-confidence or poor scans |

---

## 4. Demo screenshots

### Home page

Product overview: verify first, then register or hold.

![Home page](backend/demo/01-landing.png)

### Intake queue

After processing: counts, charts, cost / speed, and the invoice list with status.

![Intake queue](backend/demo/02-intake-queue.png)

### Review page

Original invoice on the left. Editable fields and line items on the right. Check results below.

- **Auto-Registered** → already posted
- **Needs Review** → edit if needed, then Approve & Register or Reject

![Review workspace](backend/demo/03-review-workspace.png)

All demo files: [`backend/demo/`](backend/demo/)

### Demo video

≤3 minute walkthrough: [`backend/demo/04-demo-walkthrough.mp4`](backend/demo/04-demo-walkthrough.mp4)

---

## 5. Project structure

```text
take-home/
├── run.py                      # One command: start both services, or run batch
├── requirements.txt            # Python packages
├── .env.example                # Copy to .env and add OPENAI_API_KEY
├── README.md                   # This file
├── SUBMISSION.md               # Take-home write-up
├── TAKE_HOME.md                # Original assignment
│
├── frontend/                   # Web UI (no build step)
│   ├── index.html              # Home / landing
│   ├── app.html                # Intake queue
│   ├── review.html             # Human review page
│   ├── css/
│   │   └── styles.css          # Shared styles
│   └── js/
│       ├── api.js              # Calls to /api/*
│       ├── shell.js            # Nav + accounting status
│       ├── app.js              # Queue, charts, upload / batch progress
│       └── review.js           # Review form, checks, approve / reject
│
└── backend/
    ├── accounting_api.py       # Mock accounting API (fixed; do not change)
    ├── invoices/               # 12 sample invoices (PDF / JPG)
    ├── demo/                   # Screenshots + demo video + batch_summary.json
    ├── data/                   # Runtime DB, uploads, previews (local only)
    └── app/                    # Intake pipeline
        ├── main.py             # FastAPI routes + serves frontend
        ├── config.py           # Settings from .env
        ├── ingest.py           # File → page images
        ├── extractor.py        # GPT-4o → structured fields
        ├── verifier.py         # 7 Python checks
        ├── pipeline.py         # Ingest → extract → verify → route / post
        ├── accounting_client.py# Talks to port 8080
        ├── store.py            # SQLite queue / history
        └── models.py           # Data shapes
```

| Path | Job |
|---|---|
| `run.py` | Starts accounting API + web app, or batch mode |
| `backend/app/ingest.py` | Turns PDF / JPG into page images |
| `backend/app/extractor.py` | Asks GPT-4o for invoice fields |
| `backend/app/verifier.py` | Checks the AI result in Python |
| `backend/app/pipeline.py` | Full path + auto-post / hold / block |
| `backend/accounting_api.py` | Fake company accounting system |
| `frontend/` | What the user clicks |

---

## 6. What we left out (on purpose)

Kept inside the assignment time budget. Details: [`SUBMISSION.md`](SUBMISSION.md)

- Email / folder watch intake
- Login / multi-user permissions
- Docker / heavy frontend frameworks
- Auto-creating new suppliers
