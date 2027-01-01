# Upstage Document Intelligence Pipeline

Batch document processing built on Upstage APIs: **classify** incoming images, **extract** bank-statement data with OCR + Information Extract, route uncertain results to a **human-in-the-loop** review UI, **mask PII** before storage, and produce a **batch report** (quality, review workload, latency, cost) narrated by Solar.

> Status: scaffold. Start with [`docs/design.md`](docs/design.md) — it splits the system into features (F1–F9), milestones (M0–M8), and a verification checklist for the Upstage API details.

## What it does

1. **Upload** a batch of images (duplicate files and duplicate statements are detected and flagged in the UI).
2. **Classify** each image: `invoice`, `receipt`, `passport`, `bank_statement`. Low-confidence results go to a review queue.
3. **Extract** (bank statements only): owner name, account number, balance, deposit amount, and a transaction table, with word-level locations.
4. **Gate**: confidence from Information Extract and OCR, a grounding check against OCR text, format checks, and running-balance reconciliation decide whether a person must review.
5. **Review**: side-by-side UI — original image with highlighted words on the left, editable values on the right.
6. **Store** masked PII only; accounts are keyed by an HMAC of the account number; transactions are inserted idempotently.
7. **Report** per batch: category share, API vs. processing success rates, review counts, field correction rate, latency, estimated cost, and a Solar-written summary.

## Quickstart

```bash
cp .env.example .env            # fill in UPSTAGE_API_KEY and HMAC_SECRET

# backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
uvicorn docflow.main:app --reload --port 8000

# frontend (new terminal)
cd frontend
npm install
npm run dev                     # http://localhost:5173
```

## Repository layout

```
config/          rate card for the cost proxy
docs/            design spec and decision records
backend/         FastAPI service (src/docflow)
frontend/        React + TypeScript UI
scripts/         dataset download, headless batch run, evaluations
evals/           evaluation outputs and notes
```

## Privacy

Raw owner names and account numbers are never written to the database or logs. Raw extraction output and images are kept in a temporary blob store, without a time limit while a document waits for review. Nothing is deleted by age, and deletion after storing arrives with M5. See Retention in design spec F6.

## Limitations

No authentication, single-page images only, cost is an estimate (proxy), transaction descriptions are stored as extracted. See design spec §7.
