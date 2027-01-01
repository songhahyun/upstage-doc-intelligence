# M3 test cases: extraction and gate

Covers F3 and F4 ([design.md](design.md#f3--ocr-and-information-extraction)). Sections 1–4 are automated and make **no API call**: every Upstage request is mocked, and an unmocked request fails the test. Section 5 is a manual check against the real API.

```bash
cd backend
pytest tests/test_gate.py tests/test_extract_clients.py tests/test_extraction_pipeline.py tests/test_extraction_concurrency.py
```

Fixtures in `backend/tests/fixtures/upstage/` are two recorded statements with names, numbers and descriptions replaced: `*_consistent.json` (passes the gate) and `*_inconsistent.json` (goes to review).

## Latest run

| | |
|---|---|
| Run at | 2027-01-01 12:28:57 – 12:29:14 (UTC+09:00) |
| Code | `8f7fc6a` |
| Cases (sections 1–4) | **Pass 33 / 33 (100.0%) · Fail 0 / 33 (0.0%)** |
| Automated tests | 106 of 106 passed |

A case passes only if every automated test behind it passes. Section 5, the manual check with the real API, has its own results: 4 of 4 passed (R3 on its second run).

X6 failed in some runs on 2027-01-01 because of its test setup (several app instances closed a shared HTTP client). It now starts the app once and passed 12 repeated runs.

Previous run: 2026-12-29 16:27:45 – 16:28:18 (UTC+09:00), `b3ceabf`, 32 of 33 cases passed; X10 failed because of its test setup ([details](#x10-fixed-test-setup)).

## 1. Gate rules (`test_gate.py`)

**Pass 8 / 8 (100.0%) · Fail 0 / 8 (0.0%)** — 53 of 53 automated tests passed.

| ID | Rule | Must be reviewed | Must not be reviewed | Result |
|---|---|---|---|---|
| G1 | IE confidence | `low` on a value | `low` on an empty optional value | Pass |
| G2 | OCR confidence | 0.899 with `τ_ocr` 0.90 | exactly 0.90 | Pass |
| G3 | Grounding | value differs from the OCR text; no location; no OCR words there | same amount in another format; carried-down date | Pass |
| G4 | Format | name without letters, account number without digits, two amounts in one field, negative deposit, `31 Feb`, numeric dates whose day and month order is unclear | empty value; negative balance; `11/18/2021`, `29-Nov-2017` | Pass |
| G5 | Required fields | empty owner, account number or balance; masked account number (`XXXXXXXX1284`); balance `-` | empty `deposit_amount` or `bank_name` | Pass |
| G6 | Running balance | credit read as a debit; statement balance differs from the last row | newest-first order; rows without balances (skipped) | Pass |
| G7 | Deposit total | total differs from the credits; total above 0 with no credit | no total printed (skipped); total 0 with no credit | Pass |
| G8 | Row structure | opening or closing row without a balance; footer read as a row; row after the closing row (newest-first: above it) | complete table; newest-first with the closing row on top | Pass |

## 2. API clients (`test_extract_clients.py`)

**Pass 6 / 6 (100.0%) · Fail 0 / 6 (0.0%)** — 30 of 30 automated tests passed.

| ID | Case | Expected | Result |
|---|---|---|---|
| C1 | Request shape | IE: `standard` mode, word locations, confidence, full schema. OCR: multipart with a neutral file name | Pass |
| C2 | Recorded responses | values, confidence and 0–1 boxes are parsed | Pass |
| C3 | Missing optional values or missing evidence | no failure; values without evidence are left for the gate | Pass |
| C4 | 4xx or unreadable response | an `ocr_…` / `extract_…` error code, no retry | Pass |
| C5 | 429, timeout | retried; one recorded attempt each. A `429` waits as long as the API asks (at most 60 s), and so do other calls to that API | Pass |
| C6 | Personal data | not shown by `repr()` | Pass |

## 3. Pipeline (`test_extraction_pipeline.py`)

**Pass 8 / 8 (100.0%) · Fail 0 / 8 (0.0%)** — 10 of 10 automated tests passed.

| ID | Case | Expected | Result |
|---|---|---|---|
| P1 | Consistent statement | `AUTO_APPROVED`, no review task, three `api_calls` rows | Pass |
| P2 | Inconsistent statement | `EXTRACTION_REVIEW`, one task with reason codes, flagged fields stored | Pass |
| P3 | Personal data | raw name and account number absent from the database and logs; raw responses only in the blob store | Pass |
| P4 | Reviewer labels `bank_statement` | extraction runs once | Pass |
| P5 | Any other label | no OCR or IE call | Pass |
| P6 | OCR fails | `FAILED`, IE not called | Pass |
| P7 | IE fails, then retry | resumes at extraction, not at classification | Pass |
| P8 | Gate crashes | `FAILED`, paid calls stay recorded, exception text not logged | Pass |

## 4. Concurrency and settings (`test_extraction_concurrency.py`)

**Pass 11 / 11 (100.0%) · Fail 0 / 11 (0.0%)** — 13 of 13 automated tests passed.

| ID | Case | Expected | Result |
|---|---|---|---|
| X1 | Batch larger than `MAX_CONCURRENCY` | the number of documents in progress reaches the limit and never exceeds it | Pass |
| X2 | Many threads, one rate limiter | calls are spaced, whichever thread makes them | Pass |
| X3 | Default settings | 4 documents, Classify 1.5 per second, OCR 3 per second, IE 0.8 per second | Pass |
| X4 | One document fails | the rest of the batch finishes | Pass |
| X5 | IE keeps answering 429 | `FAILED` with `extract_http_429` after 3 attempts | Pass |
| X6 | Three retries at once | one is accepted, two get 409, one IE call | Pass |
| X7 | Same document extracted again | fields replaced, not duplicated | Pass |
| X8 | `TAU_OCR` changed | the gate uses the new value | Pass |
| X9 | Mixed batch | only the confident bank statement is extracted | Pass |
| X10 | Two uploads at once | together they stay within `MAX_CONCURRENCY` | Pass |
| X11 | Review decision while all slots are busy | extraction waits for a free slot, then runs | Pass |

### X10: fixed test setup

`test_two_uploads_share_the_limit` failed in the 2026-12-29 run and in 12 of 12 repeats that day. It now passes, also in 12 of 12 repeats on 2026-12-31.

- **Cause: the test setup, not the limit.** Both upload threads started the application on an empty database at the same moment. Each start creates the tables, and the second one failed with `table batches already exists`. No upload ran, so the limit was never tested.
- **Fix.** The test starts the application once and sends the two uploads from two threads.
- **The test detects a missing limit.** With the server-wide limit removed on purpose, the fixed test failed 3 of 3 runs (2026-12-29).
- **Related risk in production.** Two server processes started together on an empty database could collide the same way. The project runs a single process, and migrations (M9) will replace table creation at startup.

## 5. Manual check with the real API (paid, about $0.05 per statement)

**Pass 4 / 4 (100.0%) · Fail 0 / 4 (0.0%)**

Run on 2026-12-31 between 16:45:56 and 16:54:39 (UTC+09:00) with the code of `b3ceabf`. Results were read from the local database afterwards. Estimated cost: $0.37 (8 statements and 1 invoice). R3 was run again on 2027-01-01 at 12:29:01 (UTC+09:00) with the `429` fix (about $0.23).

| ID | Steps | Expected | Uploaded at (UTC+09:00) | Actual | Result |
|---|---|---|---|---|---|
| R1 | Upload one consistent statement | `AUTO_APPROVED`; `word` granularity returns `word_coordinates` (recorded responses used `all`) | 16:49:47 | `00898408`: `AUTO_APPROVED` in 19 s, 0 of 95 values flagged; every printed value has a location | Pass |
| R2 | Upload one statement with a missing or masked account number | `EXTRACTION_REVIEW` with `required_missing` | 16:51:10 | `ae9c7f4b`: `EXTRACTION_REVIEW` with `required_missing`, also `balance_mismatch` and `deposit_total_mismatch` | Pass |
| R3 | Upload five statements together | all finish; no `429` rows in `api_calls` | 2027-01-01 12:29:01 | `d8fd426d`, `d1243862`, `e48345c0`, `eb2c4fab`, `f0bf7427`: all finished in 35 s, none `FAILED`; 15 API calls, every one `200` on the first attempt | Pass (first run 2026-12-31 16:54:09: **Fail**, see below) |
| R4 | Upload an invoice | `DONE_UNSUPPORTED`; no OCR or IE row in `api_calls` | 16:53:23 | `004f2823`: `DONE_UNSUPPORTED`; only a Classify row | Pass |

One more statement, `4f5e611a`, was uploaded first (16:45:56) and went to review. It is not a consistent statement (see the table below), so it does not count for R1.

### R3 failure: cause and fix

First run, 2026-12-31 16:54:09 (UTC+09:00): all five finished in 30 s, but with two `429` rows.

Information Extract answered `429` to the first two attempts for `e48345c0`; the third succeeded, so no document was lost.

- **Likely cause: no margin in the rate limit.** `UPSTAGE_EXTRACT_RPS=1` equaled the API limit. Calls leave our server one second apart, but upload time varies, so two can arrive within the same second. The exact call times are not recorded, so this is inferred from the row times and latencies.
- **Retries make it worse.** The backoff (0.5 s, then 1 s) was short, and the wait time the API sends with a `429` (`X-Upstage-RateLimit-Retry-After-*`) was ignored. A third `429` would have failed the document.
- **Fix (applied 2027-01-01).** The default is now 0.8 per second, and a `429` waits as long as the response asks.
- **Second run, 2027-01-01 12:29:01 (UTC+09:00): no `429`.** This supports the 0.8 limit, on one batch. The wait after a `429` was not needed, so it is still tested with mocks only.

### Review rate

7 of the 8 statements went to review (87.5%), with 80 of 712 values flagged (11.2%). To be improved in a later phase.

| Statement | Why it went to review | Review needed? |
|---|---|---|
| `e48345c0` | page 1 of 4: the closing balance and the deposit total cover pages we do not have | **No** |
| `ae9c7f4b` | masked account number; first page only, so both total checks fail too | Yes, for the account number |
| `4f5e611a` | the printed running balance does not add up; page 1 of 3 | Yes |
| `d1243862` | the printed running balance does not add up; 15 valid dates rejected | Yes, but not for the dates |
| `eb2c4fab` | the printed running balance is shifted by one row | Yes |
| `d8fd426d` | 468×221 px image: misread amounts; 6 valid dates rejected | Yes, but not for the dates |
| `f0bf7427` | misread descriptions in a small, cut-off screenshot; also newest first, with the top row labeled `closing` by IE, so rule 8 flagged all 10 rows below it although their balances add up | Yes, but not for the row structure |

| Rule | Statements | Values |
|---|---|---|
| Running balance (6) | 6 | 33 |
| Deposit total (7) | 4 | 4 |
| IE confidence (1) | 4 | 14 |
| Format (4) | 2 | 25 |
| OCR confidence (2) | 2 | 7 |
| Row structure (8) | 2 | 11 |
| Grounding (3) | 2 | 6 |
| Required fields (5) | 1 | 1 |

What to improve, from these results:

1. **Dates (fixed 2027-01-01).** `11/18/2021` (month first) and `29-Nov-2017` were not understood: 21 of the 80 flagged values. Month-first dates also hid an error: `12/01/2021` was read as 12 January and passed. The order is now decided per statement, and a date whose order stays unclear is reviewed.
2. **Partial statements.** Skip the closing-balance and deposit-total checks when the page is one of several ("Page 1 of 4"). This alone would auto-approve `e48345c0`.
3. **Newest-first statements (fixed 2027-01-01).** IE labeled a row with a debit `closing`, and rule 8 assumed oldest first: 10 false flags on `f0bf7427`. A row with a debit or credit is now always a transaction, and on a newest-first statement rule 8 looks for transactions above the closing row instead of below it.
4. **Do not relax the running-balance check on these results.** Apart from the mislabeled row of `f0bf7427` and the partial pages in item 2, the mismatches checked by hand (`d1243862`, `eb2c4fab`, `4f5e611a`) are printed that way in the image.
5. **Test data.** Most of these samples are templates or partial pages, so this review rate does not predict the rate on real statements. Measure it in M8 on labeled statements, together with the false-pass rate.
