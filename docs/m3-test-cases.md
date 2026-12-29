# M3 test cases: extraction and gate

Covers F3 and F4 ([design.md](design.md#f3--ocr-and-information-extraction)). Sections 1–4 are automated and make **no API call**: every Upstage request is mocked, and an unmocked request fails the test. Section 5 is a manual check against the real API.

```bash
cd backend
pytest tests/test_gate.py tests/test_extract_clients.py tests/test_extraction_pipeline.py tests/test_extraction_concurrency.py
```

Fixtures in `backend/tests/fixtures/upstage/` are two recorded statements with names, numbers and descriptions replaced: `*_consistent.json` (passes the gate) and `*_inconsistent.json` (goes to review).

## 1. Gate rules (`test_gate.py`)

| ID | Rule | Must be reviewed | Must not be reviewed |
|---|---|---|---|
| G1 | IE confidence | `low` on a value | `low` on an empty optional value |
| G2 | OCR confidence | 0.899 with `τ_ocr` 0.90 | exactly 0.90 |
| G3 | Grounding | value differs from the OCR text; no location; no OCR words there | same amount in another format; carried-down date |
| G4 | Format | name without letters, account number without digits, two amounts in one field, negative deposit, `31 Feb` | empty value; negative balance |
| G5 | Required fields | empty owner, account number or balance; masked account number (`XXXXXXXX1284`); balance `-` | empty `deposit_amount` or `bank_name` |
| G6 | Running balance | credit read as a debit; statement balance differs from the last row | newest-first order; rows without balances (skipped) |
| G7 | Deposit total | total differs from the credits; total above 0 with no credit | no total printed (skipped); total 0 with no credit |
| G8 | Row structure | opening or closing row without a balance; footer read as a row; row after the closing row | complete table |

## 2. API clients (`test_extract_clients.py`)

| ID | Case | Expected |
|---|---|---|
| C1 | Request shape | IE: `standard` mode, word locations, confidence, full schema. OCR: multipart with a neutral file name |
| C2 | Recorded responses | values, confidence and 0–1 boxes are parsed |
| C3 | Missing optional values or missing evidence | no failure; values without evidence are left for the gate |
| C4 | 4xx or unreadable response | an `ocr_…` / `extract_…` error code, no retry |
| C5 | 429, timeout | retried; one recorded attempt each |
| C6 | Personal data | not shown by `repr()` |

## 3. Pipeline (`test_extraction_pipeline.py`)

| ID | Case | Expected |
|---|---|---|
| P1 | Consistent statement | `AUTO_APPROVED`, no review task, three `api_calls` rows |
| P2 | Inconsistent statement | `EXTRACTION_REVIEW`, one task with reason codes, flagged fields stored |
| P3 | Personal data | raw name and account number absent from the database and logs; raw responses only in the blob store |
| P4 | Reviewer labels `bank_statement` | extraction runs once |
| P5 | Any other label | no OCR or IE call |
| P6 | OCR fails | `FAILED`, IE not called |
| P7 | IE fails, then retry | resumes at extraction, not at classification |
| P8 | Gate crashes | `FAILED`, paid calls stay recorded, exception text not logged |

## 4. Concurrency and settings (`test_extraction_concurrency.py`)

| ID | Case | Expected |
|---|---|---|
| X1 | Batch larger than `MAX_CONCURRENCY` | the number of documents in progress reaches the limit and never exceeds it |
| X2 | Many threads, one rate limiter | calls are spaced, whichever thread makes them |
| X3 | Default settings | 4 documents, Classify 1.5 per second, OCR 3 per second, IE 1 per second |
| X4 | One document fails | the rest of the batch finishes |
| X5 | IE keeps answering 429 | `FAILED` with `extract_http_429` after 3 attempts |
| X6 | Three retries at once | one is accepted, two get 409, one IE call |
| X7 | Same document extracted again | fields replaced, not duplicated |
| X8 | `TAU_OCR` changed | the gate uses the new value |
| X9 | Mixed batch | only the confident bank statement is extracted |
| X10 | Two uploads at once | together they stay within `MAX_CONCURRENCY` |
| X11 | Review decision while all slots are busy | extraction waits for a free slot, then runs |

## 5. Manual check with the real API (paid, about $0.05 per statement)

Not run yet. Record the date and time with the UTC offset when running it.

| ID | Steps | Expected |
|---|---|---|
| R1 | Upload one consistent statement | `AUTO_APPROVED`; `word` granularity returns `word_coordinates` (recorded responses used `all`) |
| R2 | Upload one statement with a missing or masked account number | `EXTRACTION_REVIEW` with `required_missing` |
| R3 | Upload five statements together | all finish; no `429` rows in `api_calls` |
| R4 | Upload an invoice | `DONE_UNSUPPORTED`; no OCR or IE row in `api_calls` |
