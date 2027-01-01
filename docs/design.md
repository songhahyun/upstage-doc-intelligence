# Upstage Document Intelligence Pipeline — Design Spec

| | |
|---|---|
| Status | Draft v0.1 |
| Last updated | 2026-12-21 |
| Audience | Implementers (this repo), reviewers |

This document splits the system into features (F1–F9). Each feature lists its goal, behavior, interfaces, data, UI, acceptance criteria, and dependencies, so it can be implemented and reviewed independently. Section 6 maps features to milestones.

Upstage API details were confirmed in milestone M0; the findings, evidence and decisions are in [api-notes.md](api-notes.md).

---

## 1. Overview

### 1.1 Problem

Users upload a batch of document images. The system must:

1. Classify each image as `invoice`, `receipt`, `passport`, or `bank_statement`.
2. For `bank_statement` only, run OCR + information extraction (IE).
3. Route low-confidence or invalid results to a human reviewer (human-in-the-loop, HITL).
4. Mask personal information before persisting anything.
5. Produce a **batch report**: classification results, extraction results, review workload, processing time, API cost, plus a short natural-language summary written by Solar.

### 1.2 Goals

- Use Upstage **Document Classify**, **Document OCR**, **Information Extract**, and **Solar** (report narrative only).
- Show the *engineering judgment* around the models: confidence gating, independent validation, HITL, idempotent persistence, PII minimization, cost accounting.
- Everything in the repository is written in English (portfolio use).

### 1.3 Non-goals (v1)

- No account-level analytics (balance summaries, 12-month history summaries). The schema supports them later; no feature is built.
- No authentication or multi-tenancy.
- No multi-page PDFs. Inputs are single-page `png` / `jpg` / `jpeg` images.
- No real-time balance. Extracted `balance` is the value printed on the statement.

### 1.4 Dataset

`nn-auto-bench-ds` (invoice, receipt, passport, bank statement images). Statement-level field semantics (especially `deposit_amount`) were fixed in M0 after inspecting real samples ([api-notes.md §6](api-notes.md#6-dataset-nn-auto-bench-ds)).

---

## 2. Architecture

```
┌──────────────┐ upload N files ┌────────────────────────────────────────────┐
│  Frontend    │───────────────▶│ FastAPI                                    │
│ (React/Vite) │                │  Batch → per-document pipeline (async)     │
│              │                │                                            │
│ - Upload     │                │  0. Dedupe by file hash ──▶ DUPLICATE_FILE │
│ - Dup alerts │                │  1. Upstage Document Classify              │
│ - Review     │                │     ├ cls_conf < τ_cls → CLASSIFICATION_   │
│   queue      │◀───────────────│     │   REVIEW (human picks label)         │
│ - Batch      │  status/report │     ├ non-bank_statement → DONE_UNSUPPORTED│
│   dashboard  │                │     └ bank_statement ↓                     │
└──────────────┘                │  2. Upstage OCR (word conf) +              │
       ▲                        │     Upstage Information Extract            │
       │ confirm / edit         │     (location_granularity=word)            │
       └────────────────────────│  3. Confidence Gate + validators           │
                                │     ├ pass → AUTO_APPROVED                 │
                                │     └ fail → EXTRACTION_REVIEW (HITL)      │
                                │  4. Mask PII, HMAC account key,            │
                                │     idempotent upsert → DB                 │
                                │                                            │
                                │  Cross-cutting: usage recorder, timers     │
                                └──────────────┬─────────────────────────────┘
                                               │
                                  Metrics + cost aggregator (SQL)
                                               │ numbers only
                                               ▼
                                        Solar → report narrative
```

### 2.1 Technology

| Concern | Choice |
|---|---|
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.0 |
| HTTP client | httpx (async), retry/backoff wrapper |
| DB | SQLite by default; Postgres-compatible schema |
| Concurrency | a thread per document, bounded by one `MAX_CONCURRENCY` semaphore for the whole server process (uploads, review decisions and retries share it); state persisted in DB so a restart can resume |
| Frontend | React + TypeScript + Vite, React Router, TanStack Query, Recharts |
| Tests | pytest, respx (HTTP mocking), TypeScript typecheck |
| Config | `pydantic-settings` + `.env`; rate card in `config/pricing.yaml` |

### 2.2 Document state machine

| State | Meaning | Next states |
|---|---|---|
| `UPLOADED` | stored, hashed | `DUPLICATE_FILE`, `CLASSIFYING` |
| `DUPLICATE_FILE` | same bytes already processed; no API calls made. **Terminal** | — |
| `CLASSIFYING` | calling Classify | `CLASSIFICATION_REVIEW`, `DONE_UNSUPPORTED`, `EXTRACTING`, `FAILED` |
| `CLASSIFICATION_REVIEW` | waiting for a human label | `DONE_UNSUPPORTED`, `EXTRACTING` |
| `DONE_UNSUPPORTED` | final label is not `bank_statement`. **Terminal** | — |
| `EXTRACTING` | OCR + IE + gate | `AUTO_APPROVED`, `EXTRACTION_REVIEW`, `FAILED` |
| `EXTRACTION_REVIEW` | waiting for human confirmation | `CONFIRMED`, `DISCARDED_DUPLICATE` |
| `AUTO_APPROVED` / `CONFIRMED` | accepted without / with human review | `STORED`, `FAILED` |
| `STORED` | masked data persisted. **Terminal** | — |
| `DISCARDED_DUPLICATE` | reviewer discarded a content duplicate. **Terminal** | — |
| `FAILED` | unrecoverable after retries; `failed_stage` recorded | `CLASSIFYING`, `EXTRACTING` (manual retry resumes at the failed stage) |

Transitions are enforced in `pipeline/states.py`.

---

## 3. Data model

Column types, keys and relationships of the implemented tables are in [database.md](database.md).

PII rule: **raw owner name and raw account number never reach the database or logs.** Raw extraction output lives in the temporary blob store next to the image; how long both are kept is in F6 (Retention).

| Table | Key columns | Notes |
|---|---|---|
| `batches` | `id`, `created_at`, `name` | one upload session |
| `documents` | `id`, `batch_id`, `filename`, `file_sha256` (indexed), `status`, `failed_stage`, `cls_label_model`, `cls_confidence`, `cls_label_final`, `cls_label_source` (`model`/`human`), `account_id` (nullable), `duplicate_kind` (nullable: `file`/`content_full`/`content_partial`/`content_possible`), `duplicate_of_document_id` (nullable), `rows_inserted`, `rows_skipped_duplicate`, `blob_path`, `blob_expires_at`, `error_code`, `created_at`, `updated_at` | duplicate documents are kept as rows so reports can count them |
| `extracted_fields` | `id`, `document_id`, `scope` (`document`/`transaction_cell`), `field_name`, `row_index`, `value_display`, `is_pii`, `ie_confidence`, `ocr_confidence`, `bbox_json`, `grounded`, `validation_flags_json`, `needs_review`, `human_edited`, `reviewed_at` | PII fields store the **masked** value only |
| `review_tasks` | `id`, `document_id`, `type` (`classification`/`extraction`), `status` (`pending`/`resolved`/`discarded`), `reasons_json`, `created_at`, `resolved_at` | one open task per document and type |
| `accounts` | `id`, `account_key` (UNIQUE), `hmac_key_version`, `account_number_masked`, `owner_name_masked`, `bank_name`, `created_at` | `account_key` = HMAC of normalized account number (F6) |
| `transactions` | `id`, `account_id` (nullable), `document_id`, `txn_date`, `description`, `debit` (NOT NULL, default 0), `credit` (NOT NULL, default 0), `balance` (nullable), `row_index`, `txn_fingerprint`; **UNIQUE(`account_id`, `txn_fingerprint`)**; **UNIQUE(`document_id`, `row_index`)** | `account_id` is null when the statement has no usable account number (F7); fingerprint instead of a raw multi-column unique key, because SQL treats NULLs as distinct and would let duplicates through |
| `api_calls` | `id`, `document_id`, `batch_id`, `provider`, `endpoint`, `mode`, `attempt`, `status`, `http_status`, `latency_ms`, `pages_billed`, `input_tokens`, `output_tokens`, `est_cost_usd`, `est_cost_usd_max`, `pricing_version`, `created_at` | one row per attempt, including retries and failures |
| `processing_events` | `id`, `document_id`, `stage`, `status`, `started_at`, `finished_at`, `duration_ms`, `detail_json` | stage-level timing (machine time only) |

---

## 4. Features

### F1 — Batch upload and duplicate detection

**Goal.** Accept a batch of images, never process or store the same statement twice, and tell the user clearly when a duplicate is detected.

**Behavior.**

1. `POST /api/batches` creates a batch together with its first files (multipart: `files`, optional `name`); `POST /api/batches/{id}/documents` adds more files to it. Files: `png`, `jpg`, `jpeg`; max 10 MB each; max 50 per batch. If any file is rejected, nothing is stored, and a new batch is not created either, so no batch exists without documents. A batch whose files are all file duplicates is still created: the duplicate documents belong to it.
2. **Level 1 — file duplicate (before any API call).** Compute `file_sha256`. If a document with the same hash exists in a non-failed state (anything except `FAILED`, `DUPLICATE_FILE`, `DISCARDED_DUPLICATE`), create the new document as `DUPLICATE_FILE` with `duplicate_of_document_id` set. No Upstage call is made. The saved cost is the matched document's recorded `est_cost_usd` total and is reported in F9.
3. **Level 2 — content duplicate (different image, same statement).**
   - *Preliminary check* after extraction: compute the `account_key` and transaction fingerprints from the extracted values and compare with stored transactions. Result is advisory (the account number may still be corrected in review).
   - *Authoritative check* at persist (F7): `INSERT ... ON CONFLICT DO NOTHING` on `UNIQUE(account_id, txn_fingerprint)`. Inserted vs. skipped counts are written to the document.
   - Classification: all rows existing → `content_full`; some → `content_partial`.
   - *Without a usable account number* there is no `account_key`, so a duplicate cannot be proven: two people can have the same transactions. If every transaction matches those of one stored document, the kind is `content_possible`. It only warns, and the reviewer decides (F7).
4. A reviewer can **discard** a `content_full` or `content_possible` (M5) duplicate during extraction review (`DISCARDED_DUPLICATE`).

A `FAILED` document is never matched, whatever its age: uploading the file again creates a new document that is processed from the start, with API calls. **Retry** on the failed document instead resumes at the failed stage.

**Upload response contract.**

```json
{
  "batch_id": "b_123",
  "documents": [
    {
      "id": "d_1",
      "filename": "stmt_a.png",
      "status": "CLASSIFYING",
      "duplicate": null
    },
    {
      "id": "d_2",
      "filename": "stmt_a_copy.png",
      "status": "DUPLICATE_FILE",
      "duplicate": {
        "kind": "file",
        "matched_document_id": "d_1",
        "matched_batch_id": "b_120",
        "matched_filename": "stmt_a.png",
        "matched_at": "2026-12-15T03:31:16Z",
        "overlap": null,
        "cost_saved_usd": 0.044
      }
    }
  ]
}
```

Content duplicates are detected later; the same `duplicate` object is returned by `GET /api/documents/{id}` with `kind` = `content_full` or `content_partial` and `overlap = {total, existing, new}`.

**UI — duplicate alert (`DuplicateAlert`).**

| Situation | Where it appears | Message (English) | Actions |
|---|---|---|---|
| File duplicate | toast on upload + persistent banner on the document row | “`{filename}` was already uploaded on {date} (batch {id}). It was skipped, so no API cost was incurred.” | View original · Dismiss |
| Content duplicate, all rows exist | banner on the review page and the document row | “All {total} transactions in this statement already exist for this account. Nothing new will be added.” | Discard document · Continue anyway |
| Possible duplicate, no account number (M5) | banner on the review page | “All {total} transactions also appear in `{filename}`. This statement has no account number, so check whether it is the same one.” | Discard document · Continue anyway |
| Content duplicate, partial | banner on the review page and the document row | “{existing} of {total} transactions already exist. Only {new} new rows will be added.” | Continue |

Alerts use `role="alert"`, remain visible until dismissed, and are counted in the batch report.

**Acceptance criteria.**

- Uploading the same file twice (same or different batch) creates no new `transactions` rows and makes no Upstage calls for the second upload.
- Uploading a different image of the same statement adds zero or only the missing rows.
- The UI shows the matching alert for each of the three situations.
- Duplicate documents are excluded from API/processing success-rate denominators and listed separately in the report.

**Tests.** Hash match across batches; hash match against a `FAILED` original (must be allowed to reprocess); concurrent upload of the same file in one request; fingerprint stability (whitespace/case in `description`, `None` vs. `0` for debit/credit); partial overlap counts.

**Depends on.** F7 (idempotent persist), F8 (cost-saved lookup).

---

### F2 — Document classification

**Goal.** Label every non-duplicate image with one of four categories and route uncertain results to a human.

**Behavior.**

- Call Upstage Document Classify (OpenAI-compatible chat completions, model `document-classify`; the image goes in `messages` as a base64 data URL). The four labels plus an `others` class are declared in `response_format` as a `json_schema` with one `const` and `description` per class. The label is `choices[0].message.content`; the 0–1 confidence is `confidence_score` in `tool_calls[0].function.arguments` (a JSON object here, a string in IE; accept both). See [api-notes.md §1](api-notes.md#1-document-classify).
- An image with no text is rejected with HTTP 400 (`[Input Error] No text elements were detected in the input file.`) instead of being labeled. Such a document gets a `classification` review task with reason `no_text` (a blurred statement photo can fail the same way, so a person decides). The call is recorded as successful in `api_calls`, so it does not lower the API success rate.
- A result of `others` creates a `classification` review task regardless of confidence, because the API's behavior for unrelated images is undocumented (it returns the closest class).
- Persist `cls_label_model` and `cls_confidence`.
- If `cls_confidence < τ_cls` → create a `classification` review task and set `CLASSIFICATION_REVIEW`.
- Otherwise `cls_label_final = cls_label_model`, `cls_label_source = model`.
- Final label `bank_statement` → continue to F3; any other label → `DONE_UNSUPPORTED` (tagged, no OCR/IE call, which saves cost).
- A human-assigned label sets `cls_label_source = human` and resumes the pipeline. Besides the four labels, the reviewer can pick `others` ("none of these") for an image that is not one of the four types; it ends in `DONE_UNSUPPORTED`.
- Classification starts in the background right after an upload, at most `MAX_CONCURRENCY` documents at a time over all uploads. Calls are spaced to 1.5 per second (the API allows 100 per minute). A document is claimed with a conditional status update before work starts, so it is classified once even if two runs overlap.
- HTTP 429, 5xx, timeouts and network errors are retried (`UPSTAGE_MAX_ATTEMPTS`, exponential backoff from `UPSTAGE_RETRY_BACKOFF_SECONDS`); other 4xx fail at once. A failure sets `FAILED` with `failed_stage = classify` and an `error_code` (`classify_http_<status>`, `classify_timeout`, `classify_network_error`, `classify_bad_response`, `missing_api_key`, `image_missing`, `internal_error`); `POST /api/documents/{id}/retry` classifies it again.

**Interfaces.** `clients/upstage_classify.py` (`classify(image) -> ClassificationResult(label, confidence, raw)`), `domain/classification_policy.py` (`route(result, tau_cls) -> Route`).

**Acceptance criteria.** `others` and any label outside the four categories are sent to review; threshold boundary behavior is tested (`==` τ passes); human relabeling to `bank_statement` triggers extraction exactly once.

**Depends on.** F1. **Used by.** F3, F5, F9.

---

### F3 — OCR and information extraction

**Goal.** Produce structured bank-statement data with per-field confidence and word-level locations.

**Extraction schema** (`domain/bank_statement.py`):

| Field | Type | PII | Required (default) |
|---|---|---|---|
| `owner_name` | string | yes | yes |
| `account_number` | string (the statement owner's own account) | yes | yes |
| `opening_balance` | decimal: the balance at the start of the period, from a printed summary; only used to check the first transactions (F4 rule 6) | no | no |
| `balance` | decimal (printed statement balance) | no | yes |
| `deposit_amount` | decimal: the **printed total of deposits for the period** (for example `Payments In`); review if it differs from the sum of `credit` | no | no |
| `bank_name` | string | no | no (stored on `accounts`; not part of the account key) |
| `transactions[]` | `row_type` (`opening` / `transaction` / `closing`), `date`, `description`, `debit`, `credit`, `balance` | description may contain counterparty names (see §7) | rows optional |

Amounts are requested from IE as **strings, as printed** (a `number` type turns blank cells into `0`) and parsed into decimals by our code. Opening and closing balance rows that are printed **inside the transaction table** are kept in `transactions[]` with a `row_type`, and only `transaction` rows are persisted. The schema tells IE not to make rows from a summary. If it still does, our code drops the row when its balance is printed outside the balance column or more than 4 lines away from the transactions (`domain/balance_rows.py`). Responses recorded before `opening_balance` existed keep all their rows, because the review data refers to row numbers. Our code sets the final `row_type`, in this order: (1) a row whose `debit` or `credit` is not empty and not zero is a `transaction`, even if the amount is unreadable; (2) otherwise a known label ("Opening Balance", "Balance B/F", "Closing Balance", …) makes it `opening` or `closing`; (3) otherwise IE's `row_type` is used, or `transaction` if IE gave none. When our rules overrule IE, its confidence for that `row_type` is dropped. The schema keeps document-level fields flat: IE allows no object at the first level.

**Behavior.**

1. Call Upstage OCR → words with text, confidence, bounding box. OCR runs first because it is the cheaper call: if it fails, no extraction is paid for. Calls are spaced to the API limits (OCR 3 per second, IE 1 per second).
2. Call Upstage Information Extract (model `information-extract`, `mode: standard`) with the schema and `extra_body={"location": true, "location_granularity": "word", "confidence": true}`. Locations and confidence come back in `tool_calls[0].function.arguments` (a JSON string) mirroring the schema, **one entry per field and per transaction cell**: `_value`, `confidence` (`high` / `low`), `page` (1-based) and `word_coordinates` (one 4-point box per word, 0–1 relative to the page). Unprinted values have no word boxes. See [api-notes.md §2](api-notes.md#2-information-extract).
3. Build a normalized `ExtractionResult`: for every field/cell, `value`, `ie_confidence`, word bounding boxes. OCR boxes are in pixels, so a coordinate adapter divides them by the page width and height (OCR `pages[].id` is 0-based) before they are compared with IE boxes.
4. Store the raw OCR and IE responses in the blob store (`extractions/<document_id>.json`); store masked/non-PII values and confidences in `extracted_fields`.
5. A failed call sets `FAILED` with `failed_stage = extract` and an `error_code` (`ocr_…` or `extract_…` followed by `http_<status>`, `timeout`, `network_error` or `bad_response`; or `missing_api_key`, `image_missing`, `internal_error`). A retry runs both calls again.

**Interfaces.** `clients/upstage_ocr.py`, `clients/upstage_extract.py`, `pipeline/steps/extract.py`.

**Acceptance criteria.** A recorded sample response (fixture) is parsed into `ExtractionResult` including bounding boxes; missing optional fields do not fail the call; both API calls write `api_calls` rows.

**Depends on.** F2, F8. **Used by.** F4.

---

### F4 — Confidence gate and validation

**Goal.** Decide automatically whether an extraction can be accepted, using signals that do not all come from the same model.

**Rules.** A field or transaction cell `needs_review` if any rule below fires. A **required** rule runs on every extraction. A **conditional** rule runs only when the values it needs exist; otherwise it is skipped, and a skipped rule never sends anything to review.

| # | Rule | Type | Runs when |
|---|---|---|---|
| 1 | IE confidence | Required | always |
| 2 | OCR confidence | Conditional | the value is not empty and OCR words are found at its location |
| 3 | Grounding | Conditional | the value is not empty and was read from the page (not a carried-down date or a `row_type`) |
| 4 | Format | Conditional | the value is not empty |
| 5 | Required fields | Required | always |
| 6 | Running balance | Conditional | a balance is printed on the row, and an earlier balance or `opening_balance` is known; the closing check needs the statement `balance`, and a closing row or a balance after the last transaction |
| 7 | Deposit total | Conditional | `deposit_amount` is present and readable as an amount |
| 8 | Row structure | Required | always, on every row of `transactions[]` |
| 9 | Row alignment | Conditional | at least 4 transaction rows have located values, and not more than half of them look misaligned (then the layout is like that) |

1. **IE confidence:** `ie_confidence == "low"` (IE confidence is categorical and its threshold is undisclosed, so there is no `τ_ie`). An empty optional field is not reviewed for this reason alone.
2. **OCR confidence:** the lowest matched OCR word confidence is `< τ_ocr`.
3. **Grounding mismatch:** the extracted value does not match the OCR text inside its bounding box (after normalization). A non-empty value with no location, or with no OCR words at its location, cannot be checked and is reviewed.
4. **Format validation failure:** account number format, amount parseable and non-negative (a balance may be negative), valid date, non-empty name. A masked account number (runs of `•`, `*` or `X`) counts as missing, so it is reviewed and never becomes an account key. Numeric dates (`12/01/2021`) are read day first or month first **per statement**: a number above 12 anywhere in the date column settles it, otherwise the order in which the table is sorted by date. If neither does, the affected dates are reviewed, not guessed.
5. **Required field missing:** `owner_name`, `account_number`, `balance`; more may be added after the whole dataset is checked.
6. **Running-balance mismatch:** every printed balance must equal the balance printed before it, plus the credits and minus the debits since then (tolerance 0.01). Rows without a balance are included in that sum, because many statements print the balance only once a day. A `closing` row must equal the balance after the last transaction. The check starts from the `opening` row; without one it starts from `opening_balance`, and without both from the first printed balance, so the first transaction is not checked. Our code never adds rows. The check runs in printed order and reversed order and uses the order with fewer mismatches, because statements may be newest-first. The statement `balance` must equal the `closing` row, or the balance after the last transaction; one of the two is enough. If the closing row itself does not add up, only that row is flagged. Without a closing row, `balance` is flagged. This is expected on page 1 of a longer statement, where the end balance includes transactions that are not on the page.
7. **Deposit-total mismatch:** `deposit_amount` must equal the sum of `credit` over the `transaction` rows (tolerance 0.01); a mismatch flags `deposit_amount`. A total above 0 with no extracted credit is also a mismatch, because the credits were probably missed. When `deposit_amount` is empty the rule is skipped, and the field is never filled with the computed sum. Rule 6 does not use `deposit_amount`, so it cannot catch a wrong total.
8. **Row structure:** an `opening` or `closing` row without a balance; a `transaction` row without any amount (`debit`, `credit` and `balance` all empty), which is usually a page footer or notice read as a row; a `transaction` row below the `closing` row, or above it when the statement is newest-first; a `transaction` row with an amount but no description, when other rows have one (descriptions read one line off); a `transaction` row with both a debit and a credit (two rows read as one). Rule 6 cannot see the last two, because the sum stays the same. A statement counts as newest-first only if rule 6 picks the reversed order and more than half of the balances it checks add up that way; otherwise the rows are taken as oldest-first.
9. **Row alignment:** the description and the amounts of a `transaction` row must be printed on the same line, judged by their word boxes. IE reads each word at the right place but can join words of neighboring lines into one row; rules 6 and 8 miss this when the amounts are right and no cell is empty. A description may span several lines, with the amount next to any of them or between them. The tilt of a photo is measured from all rows and removed first. Like rules 1–3 it is about how the page was read, so it is not re-run on a reviewer's values.

A document passes the gate only if no field/cell needs review. Otherwise an `extraction` review task is created with the list of reasons: one code per rule (`GateFlag` in `domain/enums.py`), and each flagged value keeps its own codes in `extracted_fields`. For rules 6 and 7 the detail gives the computed value and the difference (value minus computed), for example `expected 751,548.72, difference -31,600.00`.

**Initial thresholds** (config, to be tuned with evals): `τ_cls = 0.90`, `τ_ocr = 0.90`.

**Interfaces.** `domain/confidence.py` (OCR↔field word matching, per-field decision), `domain/validators.py` (format and row checks, `reconcile_running_balance`, `check_deposit_total`), `pipeline/steps/gate.py`.

**Acceptance criteria.** Each rule has a unit test; the gate returns reasons per field; reconciliation handles both orderings and missing balances; conditional rules are tested both when they run and when they are skipped.

**Depends on.** F3. **Used by.** F5, F9.

---

### F5 — Human-in-the-loop review

**Goal.** Let a person resolve exactly the items the system is unsure about, with minimal effort.

**Review queue.** `GET /api/review/tasks?type=&status=&batch_id=` lists tasks; the UI filters by type and shows how many days each task has been waiting. A task waits without a time limit: `BLOB_TTL_HOURS` does not apply to a document in `CLASSIFICATION_REVIEW` or `EXTRACTION_REVIEW`.

**Classification review page.** Image on the left, the four labels (plus "None of these") as buttons on the right, model label + confidence + review reasons displayed; keys 1–5 pick a label. Selecting a label resolves the task (`POST /api/review/tasks/{id}/classification {label}`) and opens the next pending classification task. A second decision on a closed task returns 409.

**Extraction review page.**

- Left: the original image with **word-level highlights** for items that need review, colored by kind of reason (invalid or missing, does not add up, row may be misread, reading unsure); selecting a field scrolls/zooms to its box, and clicking a box selects its field. The mouse wheel zooms at the pointer (50–600%) and dragging moves the page.
- Right: editable form for document-level fields; below it a **transaction table** where low-confidence or mismatching cells are highlighted per cell (fallback: per row if cell locations are unavailable).
- A value the reviewer changed turns gray and shows “Edited · Restore” instead of the confidences, which are about the model's value. If a rule still fails on the new value, it keeps the color of that reason.
- Each field shows the model value, confidence badges, and the reasons. Each transaction cell shows the same two confidences (Information Extract and OCR) in small type under its value; selecting a marked or edited cell opens a small box next to it with the reasons and the model value (closed with Esc or by leaving the cell).
- Rows can be removed (a footer read as a row), restored and added. An empty date means "the same as the row above".
- When the day and month order of the dates is unclear (rule 4), the reviewer picks it once for the whole statement.
- Duplicate banner (F1) is shown at the top when a preliminary duplicate was found (M5, with the detection).
- Actions, all `POST /api/review/tasks/{id}/extraction`: `{"action": "check", "values"}` validates without saving and runs after every edit; `{"action": "confirm", "values"}` takes the full corrected values; `{"action": "discard"}` is allowed for a `content_full` duplicate only (from M5 also `content_possible`).
- The server re-runs rules 4–8 of F4 on submitted values (rules 1–3 and 9 are about how the page was read). The reviewer cannot confirm values that fail format validation (rule 4). The other rules only warn, because some statements really print such values.
- Edited fields set `human_edited = true`; these feed the field correction rate (F9). The gate's flags are kept.
- Confirmed values go to the temporary blob store (`extractions/<document_id>.confirmed.json`) for F7; the database gets the masked display values only.
- Unsaved edits are kept in the browser tab (`sessionStorage`) until the task is decided.
- The values can be reviewed and confirmed at any time. Only if the raw extraction file is missing can the task no longer be confirmed.

**Acceptance criteria.** Reviewer can resolve a task using only keyboard and mouse; confirmed values replace model values before persistence; resolved tasks disappear from the pending queue; refresh does not lose state.

**Depends on.** F2, F4. **Used by.** F7, F9.

---

### F6 — PII masking and account key

**Goal.** Persist only masked PII, but still be able to group transactions by account.

- **Masking** (`privacy/masking.py`): names keep the first character (and last for 3+ character Hangul names), e.g. `홍길동 → 홍*동`, `John Smith → J*** S****`; account numbers keep the last 4 alphanumeric characters and preserve separators, e.g. `123-456-789012 → ***-***-**9012`.
- **Account key** (`privacy/account_key.py`): `HMAC-SHA256(secret, normalize(account_number))`, hex-encoded. Normalization strips whitespace, `-`, `.` and uppercases. Bank name is excluded (decided in M0): extraction may miss it, which would split one account into two keys. Revisit only if account numbers from two banks collide.
- This is a **keyed one-way hash**, not encryption: it is a pseudonymous join key and the raw number cannot be recovered from the database.
- `hmac_key_version` is stored per account to allow rotation (re-keying requires the raw number, so rotation applies to new data only; documented limitation).
- No PII in logs; the Solar prompt contains aggregate numbers only.
- **Retention of raw values and images** (temporary blob store):

  | Document | Kept |
  |---|---|
  | waiting for a review | until a person decides, without a time limit |
  | `AUTO_APPROVED`, `CONFIRMED` | until it is stored (F7) |
  | `STORED`, `DISCARDED_DUPLICATE` | deleted at once (M5) |
  | `FAILED`, `DONE_UNSUPPORTED` | no longer served after `BLOB_TTL_HOURS`; the files stay on disk, and a retry can still use them |

  > **Note: no time-based deletion.** Files are not deleted by age. This is deliberate, because a reviewer may come back after days, but it means that unmasked names and account numbers of unreviewed, failed and unsupported documents stay on disk indefinitely. The queue shows the days waited so that old tasks are noticed. Before real personal data is processed, decide on a maximum retention, a cleanup job, and what happens to a task whose files it removes.
- Production note (ADR): a real system would use envelope encryption with a KMS and/or tokenization for stored PII; this project minimizes retention instead.

**Acceptance criteria.** Key is stable across formatting differences and changes with the secret; empty input raises; masks are deterministic; a test scans DB rows and log output for raw values after an end-to-end run.

---

### F7 — Persistence and idempotency

**Goal.** Store confirmed data safely and make re-runs harmless.

- Upsert `accounts` by `account_key`, when the confirmed account number is usable.
- Insert `transactions` with `ON CONFLICT DO NOTHING` on `(account_id, txn_fingerprint)`. Fingerprint = SHA-256 of `date | normalized description | debit | credit | balance`, where description is case-folded with collapsed whitespace and `None` debit/credit equals `0`. Including the running balance keeps two legitimate identical same-day purchases distinct.
- **No usable account number** (empty or masked; always reviewed first, F4 rule 5): the statement is stored as well.
  - No `accounts` row is created, and `account_id` stays null on the document and its transactions. The masked owner and bank name remain in `extracted_fields`.
  - SQL treats nulls as distinct, so `UNIQUE(account_id, txn_fingerprint)` does not stop duplicates here. `UNIQUE(document_id, row_index)` makes re-running the same document harmless; `row_index` is the position in the confirmed rows.
  - The same statement as a different image is not blocked automatically. The preliminary check compares its fingerprints with each stored document, with or without an account. If all match one document, it is `content_possible`, and the reviewer discards it or stores it anyway.
  - The same file is still caught by its hash (F1 level 1).
- Write `rows_inserted` / `rows_skipped_duplicate` and the final `duplicate_kind` to the document.
- Persist and status change happen in one DB transaction; a failure leaves the document in `FAILED` with `failed_stage = persist`.
- Delete the raw blob and image when the document becomes `STORED` or `DISCARDED_DUPLICATE`. There is no deletion by age (F6, Retention). The persist step reads the blobs whatever their age.

**Acceptance criteria.** Persisting the same confirmed result twice inserts 0 rows the second time, with and without an account number; a statement without one is stored with `account_id` null; counts are correct; blob is removed after `STORED`.

**Depends on.** F5, F6. **Used by.** F1 (authoritative duplicate check), F9.

---

### F8 — Usage recording, timing, and cost

**Goal.** Make cost and latency measurable per call, per stage, and per batch.

- Every external call goes through a wrapper that writes one `api_calls` row per attempt (including failures and retries).
- **Retry policy:** exponential backoff on `429`/`5xx`/timeouts, max 3 attempts; no retry on other `4xx`. A `429` with `X-Upstage-RateLimit-Retry-After-*` waits until the time it gives (at most 60 s), and new calls to the same API wait too.
- **Cost.** Upstage has no usage/billing query API (usage and invoices are console-only; checked in M0, [api-notes.md §4](api-notes.md#4-billing-and-usage)), so cost is a **proxy**: `pages_billed × per-page rate` for Document AI, and `tokens × per-token rate` for Solar.
  - Rates come from `config/pricing.yaml` with `version`, `source_url`, and an as-of date. Rates in the repo were copied from the public price page and must be re-verified before reporting.
  - `pages_billed` comes from the response if present (OCR `numBilledPages`), else from the input page count (Classify and IE report tokens only).
  - IE is called in `standard` mode explicitly, so its tier and cost are known. If a call ever uses an automatic Standard/Enhanced mode and the applied tier is not reported, store `est_cost_usd` (Standard) and `est_cost_usd_max` (Enhanced) and display a range labeled *estimated*.
- `CostProvider` interface with `ProxyCostProvider` now; an `UpstageBillingProvider` can be added later and used to reconcile against the proxy.
- `stage_timer` records `processing_events` (machine time only; human waiting time is tracked separately via review task timestamps).

**Acceptance criteria.** Retried calls produce multiple rows; a failed call still records latency and status; cost totals for a fixture batch equal hand-computed values; changing `pricing.yaml` changes new estimates without altering stored ones (each row keeps `pricing_version`).

---

### F9 — Batch report and dashboard

**Goal.** Summarize a batch: what was processed, how well, how much human work was needed, how long it took, and what it cost.

**Metrics** (all computed in SQL/Python, never by the LLM). Duplicate documents (`DUPLICATE_FILE`) are excluded from the denominators below and counted separately.

| Area | Metric | Definition |
|---|---|---|
| Overview | documents, duplicates | counts by `duplicate_kind`; `cost_saved_by_dedupe` = sum of matched documents' cost |
| Classification | category share | final label distribution over the four categories |
| | **API success rate** | classify calls without error / classify calls |
| | **Processing success rate** | API-successful documents with `cls_confidence ≥ τ_cls` / API-successful documents |
| | review needed | classification tasks created (pending / resolved) |
| Extraction | **API success rate** | OCR + IE calls without error / calls |
| | **Processing success rate** | documents that passed the gate without review / documents with successful extraction calls |
| | review needed | extraction tasks created (pending / resolved) |
| | **Field correction rate** | (a) human-edited fields / fields shown in review; (b) human-edited fields / all extracted fields; breakdown per field |
| Overall | final success rate | (auto-approved + human-confirmed) / non-duplicate documents |
| Time | processing time | per stage and end-to-end: mean, p50, p95 (machine time); `review_turnaround` reported separately |
| Cost | total, per document | estimated (range when applicable), `pricing_version` shown |
| | per stage | classify / OCR / IE / Solar |
| | **cost per successful document** | total cost (including retries and failures) / final successes |
| | **classification-gating savings** | non-bank documents × (OCR + IE unit cost) |

Pending vs. resolved review counts are shown separately so the report can be viewed while review is in progress.

**Narrative.** After metrics are computed, send **numbers only** (no filenames, no PII) to Solar using `reporting/prompts/batch_report_v1.md`. The model writes a short summary: overview, notable findings (e.g., which fields drive review), and suggestions (e.g., threshold tuning). The report page always shows the deterministic numbers; the narrative is optional and regenerable (`POST /api/batches/{id}/report/narrative`). If Solar fails, the report still renders.

**Dashboard.** Category share chart, API-vs-processing success funnel, review funnel (auto / reviewed-confirmed / pending), latency breakdown, cost breakdown, duplicate counts, narrative panel.

**Acceptance criteria.** Metrics for a fixture batch match hand-computed expectations; denominators exclude duplicates; narrative generation failure does not break the report endpoint; no PII in the Solar request (asserted in a test).

**Depends on.** F1–F8.

---

## 5. Cross-cutting

### 5.1 API summary

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness |
| POST | `/api/batches` | create a batch with its first files (F1) |
| POST | `/api/batches/{id}/documents` | add files to a batch (F1) |
| GET | `/api/batches/{id}` | batch status and counters |
| GET | `/api/documents/{id}` | document detail incl. `duplicate` info |
| GET | `/api/documents/{id}/image` | image (until TTL) |
| POST | `/api/documents/{id}/retry` | resume a `FAILED` document |
| GET | `/api/review/tasks` | review queue (F5) |
| GET | `/api/review/tasks/{id}` | task detail with fields, boxes, reasons |
| POST | `/api/review/tasks/{id}/classification` | resolve classification review |
| POST | `/api/review/tasks/{id}/extraction` | check, confirm or discard extraction review |
| GET | `/api/batches/{id}/report` | metrics + cost (F9) |
| POST | `/api/batches/{id}/report/narrative` | (re)generate Solar narrative |

### 5.2 Configuration

| Variable | Purpose |
|---|---|
| `UPSTAGE_API_KEY`, `UPSTAGE_BASE_URL` | API access |
| `UPSTAGE_TIMEOUT_SECONDS`, `UPSTAGE_MAX_ATTEMPTS`, `UPSTAGE_RETRY_BACKOFF_SECONDS` | per-request timeout and retry policy |
| `SOLAR_MODEL` | model for the narrative (set per the current model lineup and `pricing.yaml`) |
| `UPSTAGE_CLASSIFY_RPS`, `UPSTAGE_OCR_RPS`, `UPSTAGE_EXTRACT_RPS`, `UPSTAGE_EXTRACT_TIMEOUT_SECONDS` | API rate limits (0 turns one off) and the longer IE timeout |
| `TAU_CLS`, `TAU_OCR` | thresholds (IE confidence is `high` / `low`, so there is no `TAU_IE`) |
| `HMAC_SECRET`, `HMAC_KEY_VERSION` | account key |
| `DATABASE_URL`, `BLOB_DIR`, `BLOB_TTL_HOURS` | storage |
| `MAX_CONCURRENCY` | documents processed at once, per server process; run a single process, since each one has its own limits |
| `PRICING_PATH` | rate card |

### 5.3 Error handling

Errors are recorded with `error_code` and `failed_stage` on the document; the batch continues with other documents. `FAILED` documents count against API success rates and can be retried manually.

### 5.4 Testing and evaluation

- **Unit:** masking, account key, fingerprint, reconciliation, gate rules, state transitions, cost math.
- **Integration (mocked HTTP with recorded fixtures):** full pipeline for bank statement, non-bank document, low-confidence classification, failing validation, duplicate file, partial content duplicate.
- **Evals (`evals/`, real API):** classification accuracy per category; extraction accuracy per field vs. ground truth if available; a sweep of τ values plotting *review rate vs. false-pass rate*; cost per correct document.
- **Privacy test:** after an end-to-end run, scan DB and logs for raw names/account numbers.

### 5.5 Deployment

Target: a public demo on a PaaS such as Render (milestone M9). Such platforms give each service an **ephemeral filesystem**: local files are lost on every redeploy and restart, and on free plans also when an idle service spins down. The local defaults (`data/docflow.db`, `data/blobs/`) therefore cannot be used as they are.

| Concern | Plan |
|---|---|
| Database | Managed Postgres through `DATABASE_URL` (the schema is Postgres-compatible; add a Postgres driver). Losing the database would lose the duplicate history, stored transactions and cost records. |
| Schema changes | `create_all` creates missing tables but never alters existing ones, so a persistent database needs migrations (Alembic) before the first deploy. |
| Images and raw extraction output | An S3-compatible implementation of `BlobStore` (for example S3 or Cloudflare R2), selected by configuration. Do not use a bucket lifecycle rule that deletes by age: it would remove documents that still wait for a review (F6, Retention). |
| Frontend | Static build (`vite build`). The client calls relative `/api` paths, so the API must be same-origin: a rewrite rule on the static site or serving the build from FastAPI. |
| Secrets | `UPSTAGE_API_KEY`, `HMAC_SECRET` as platform environment variables, never in the image. `HMAC_SECRET` must stay the same across deploys: a new secret gives the same account a new key (F6). |
| Health check | `GET /api/health`. |

**Open decisions for M9.**

- **Access to a public demo.** There is no authentication (§1.3), so anyone with the URL could upload files and spend Upstage credit. Options: a shared access token or HTTP basic auth in front of the API, a daily upload cap, or both.
- **Blob storage.** Object storage, or keep the ephemeral filesystem for a demo and mark documents whose image is lost as `FAILED` (`error_code = blob_missing`).
- **Hosting.** Free-plan limits (spin-down, managed-database expiry) change over time; check them when M9 starts.

---

## 6. Milestones

| # | Milestone | Features | Exit criteria |
|---|---|---|---|
| M0 | API and data verification | — | Resolve every open API question (§8); save real response fixtures; pick `deposit_amount` semantics; decide `bank_name` usage |
| M1 | Skeleton, upload, dedupe | F1 (file level) | Batch upload works; duplicate file alert end-to-end with no API call |
| M2 | Classification and review | F2, F5 (classification) | Low-confidence documents reach the queue and resume after labeling |
| M3 | Extraction and gate | F3, F4 | Fixture-based extraction and all gate rules tested |
| M4 | Extraction review UI | F5 (extraction) | Highlights, edit and confirm working on real samples; discard working on test data |
| M5 | Persistence, masking, content dedupe | F6, F7, F1 (content level) | Re-upload adds zero rows when the account number is known; statements without one are stored, with a warning for a possible duplicate; privacy scan test passes; duplicate banner and discard working on real samples |
| M6 | Usage and cost | F8 | `api_calls` complete; cost totals verified against hand calculation |
| M7 | Report and dashboard | F9 | Metrics, charts, Solar narrative with graceful fallback |
| M8 | Evals and polish | — | Threshold sweep results in README, demo GIF, limitations section |
| M9 | Deployment | — (§5.5) | Public demo URL; data survives a redeploy and a restart; migrations in place; secrets set on the platform; access to the demo restricted; deploy steps in README |

---

## 7. Risks and limitations

- **Transaction descriptions may contain personal names** (counterparties). v1 stores them as extracted; an optional regex/NER masking pass is a documented extension.
- **Raw personal data has no maximum retention.** Images and unmasked values of unreviewed, failed and unsupported documents stay on disk until someone deletes them (F6, Retention).
- **Statements without an account number** can be stored twice if a reviewer continues past the warning (F7).
- **No authentication:** anyone with network access to the app can see all batches. Acceptable for a demo; stated in the README.
- **Cost is an estimate** until a billing source is available; Standard/Enhanced auto mode can only be bounded as a range if the tier is not reported.
- **HMAC key rotation** cannot re-key historical accounts (raw numbers are not retained).
- **Single-page images only**; multi-page PDFs are future work.
- **Pricing and model lineup change over time**; `pricing.yaml` carries an as-of date and version for that reason.

---

## 8. Verification checklist for M0

See [api-notes.md](api-notes.md)