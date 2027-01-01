# Database schema

This page describes the tables, their columns, keys and relationships. The source of truth for implemented tables is [`backend/src/docflow/storage/models.py`](../backend/src/docflow/storage/models.py); planned tables follow [design.md §3](design.md#3-data-model). Update this page in the same PR that changes a model.

## Overview

- **Engine.** SQLite by default (`DATABASE_URL=sqlite:///./data/docflow.db`). The schema avoids SQLite-only features so it also runs on Postgres.
- **Schema creation.** On startup, `init_db` calls `Base.metadata.create_all` ([db.py](../backend/src/docflow/storage/db.py)). This creates missing tables but does **not** add columns to existing tables: after changing a column locally, delete `data/docflow.db`. Migrations (Alembic) arrive with deployment in M9.
- **Primary keys.** `batches`, `documents` and `review_tasks` use prefixed string ids (`b_…`, `d_…`, `r_…` followed by a uuid4 hex) so ids are readable in logs and URLs. Log-style tables (`api_calls`) use an auto-increment integer.
- **Timestamps.** Stored in UTC and always returned timezone-aware (`UTCDateTime`); naive datetimes are rejected on write.
- **Foreign keys.** Enforced in SQLite with `PRAGMA foreign_keys=ON` on every connection.
- **PII rule.** Raw owner names and raw account numbers never reach the database. PII columns hold masked values only (F6).

## Relationships

```mermaid
erDiagram
    batches ||--o{ documents : contains
    documents |o--o{ documents : "duplicate_of"
    batches ||--o{ api_calls : "billed to"
    documents |o--o{ api_calls : "made for"
    documents ||--o{ review_tasks : "reviewed in"
    documents ||--o{ extracted_fields : has
    documents ||--o{ processing_events : "timed by"
    accounts |o--o{ documents : "statement of"
    accounts |o--o{ transactions : holds
    documents ||--o{ transactions : "source of"
```

| From | To | Cardinality | Notes |
|---|---|---|---|
| `documents.batch_id` | `batches.id` | many → one | every document belongs to one upload batch |
| `documents.duplicate_of_document_id` | `documents.id` | many → one (self) | set when the document duplicates an earlier one |
| `api_calls.batch_id` | `batches.id` | many → one, nullable | |
| `api_calls.document_id` | `documents.id` | many → one, nullable | null for batch-level calls (e.g. the report narrative) |
| `review_tasks.document_id` | `documents.id` | many → one | at most one open task per document and type |
| `extracted_fields.document_id` | `documents.id` | many → one | |
| `processing_events.document_id` | `documents.id` | many → one | |
| `documents.account_id` | `accounts.id` | many → one, nullable | column exists since M1; the FK constraint is added in M5 |
| `transactions.account_id` | `accounts.id` | many → one, nullable | null when the statement has no usable account number |
| `transactions.document_id` | `documents.id` | many → one | the statement the row was first stored from |

## Implemented tables (M1–M3)

### `batches`

One upload session. A batch is created only together with accepted files (`POST /api/batches`), so every batch has at least one document; a batch of file duplicates only still counts.

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | string(40) | no | PK | `b_<uuid4 hex>` |
| `name` | string(200) | yes | | optional label |
| `created_at` | datetime (UTC) | no | | |

### `documents`

One uploaded file, including duplicates (kept so reports can count them). `status` follows the state machine in [design.md §2.2](design.md#22-document-state-machine).

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | string(40) | no | PK | `d_<uuid4 hex>` |
| `batch_id` | string(40) | no | FK → `batches.id`, indexed | |
| `filename` | string(255) | no | | original file name |
| `file_sha256` | string(64) | no | indexed | used for file-level duplicate detection (F1) |
| `status` | string(32) | no | | `DocumentStatus`; default `UPLOADED` |
| `failed_stage` | string(32) | yes | | stage to resume from when `status = FAILED` |
| `cls_label_model` | string(32) | yes | | label returned by Classify (F2) |
| `cls_confidence` | float | yes | | 0–1 confidence from Classify |
| `cls_label_final` | string(32) | yes | | label used for routing |
| `cls_label_source` | string(16) | yes | | `model` or `human` |
| `account_id` | integer | yes | FK → `accounts.id` from M5 | |
| `duplicate_kind` | string(16) | yes | | `file`, `content_full`, `content_partial` or `content_possible` (from M5: all rows match another document, but there is no account number) |
| `duplicate_of_document_id` | string(40) | yes | FK → `documents.id` | earlier document this one duplicates |
| `rows_inserted` | integer | yes | | transactions stored (F7) |
| `rows_skipped_duplicate` | integer | yes | | transactions skipped as duplicates (F7) |
| `blob_path` | string(500) | yes | | temporary image location |
| `blob_expires_at` | datetime (UTC) | yes | | the image and raw values are not served after this time (`BLOB_TTL_HOURS`), except while the document waits for a review; files are not deleted by age ([design.md F6](design.md#f6--pii-masking-and-account-key)) |
| `error_code` | string(64) | yes | | set on failure |
| `created_at` | datetime (UTC) | no | | |
| `updated_at` | datetime (UTC) | no | | refreshed on every update |

### `api_calls`

One row per external call attempt, including retries and failures (F8). M1 only reads it, to report the cost a duplicate file saved.

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | integer | no | PK, auto-increment | |
| `document_id` | string(40) | yes | FK → `documents.id`, indexed | |
| `batch_id` | string(40) | yes | FK → `batches.id`, indexed | |
| `provider` | string(32) | no | | e.g. `upstage` |
| `endpoint` | string(64) | no | | e.g. `document-classify` |
| `mode` | string(32) | yes | | API mode, where the endpoint has one |
| `attempt` | integer | no | | 1 for the first try; default 1 |
| `status` | string(16) | no | | `success` or `error`; Classify's "no text" HTTP 400 counts as `success` (an outcome, not a failed call) |
| `http_status` | integer | yes | | |
| `latency_ms` | integer | yes | | |
| `pages_billed` | integer | yes | | for page-billed endpoints; set on 2xx responses |
| `input_tokens` | integer | yes | | for token-billed endpoints |
| `output_tokens` | integer | yes | | |
| `est_cost_usd` | float | yes | | estimated cost (filled from M6) |
| `est_cost_usd_max` | float | yes | | upper bound when the tier is unknown (M6) |
| `pricing_version` | string(32) | yes | | version of `pricing.yaml` used (M6) |
| `created_at` | datetime (UTC) | no | | |

### `review_tasks`

Work a person must do on a document (F5). M2 creates `classification` tasks; M3 creates `extraction` tasks, resolved by extraction review (M4).

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | string(40) | no | PK | `r_<uuid4 hex>` |
| `document_id` | string(40) | no | FK → `documents.id`, indexed | |
| `type` | string(16) | no | | `classification` or `extraction` |
| `status` | string(16) | no | indexed | `pending`, `resolved` or `discarded` |
| `reasons_json` | JSON | no | | why the task exists, e.g. `["low_confidence"]`; values: `low_confidence`, `others`, `unknown_label`, `missing_confidence`, `no_text`; for extraction, one code per F4 rule: `ie_low_confidence`, `ocr_low_confidence`, `grounding_mismatch`, `not_grounded`, `invalid_format`, `required_missing`, `balance_mismatch`, `deposit_total_mismatch`, `row_structure`, `row_misaligned` |
| `created_at` | datetime (UTC) | no | | |
| `resolved_at` | datetime (UTC) | yes | | set when the task is closed |

Constraint: unique partial index `uq_review_tasks_pending` on (`document_id`, `type`) where `status = 'pending'`, so a document has at most one open task of each type. A task is closed with a conditional update (`… WHERE status = 'pending'`), so two concurrent decisions cannot both succeed.

### `extracted_fields`

One extracted statement field or transaction cell with its evidence (F3, F4). Empty values are stored too, and a re-run replaces the document's rows. Raw values stay in the temporary blob store (`extractions/<document_id>.json`; after review also `extractions/<document_id>.confirmed.json`).

Extraction review (M4) replaces `value_display` with the confirmed value and keeps the flags and `needs_review` of the gate. A row the reviewer removed stays with empty values; a row they added gets the next free `row_index`, so the printed order is only in the confirmed blob.

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `id` | integer | no | PK, auto-increment | |
| `document_id` | string(40) | no | FK → `documents.id`, indexed | |
| `scope` | string(16) | no | | `document` or `transaction_cell` |
| `field_name` | string(32) | no | | e.g. `balance`; for cells also `row_type`, `date`, `description`, `debit`, `credit` |
| `row_index` | integer | yes | | 0-based printed row; null for `document` scope |
| `value_display` | text | no | | value as printed, `""` when not printed; **masked** when `is_pii` |
| `is_pii` | boolean | no | | `owner_name` and `account_number` |
| `ie_confidence` | string(8) | yes | | `high` or `low` |
| `ocr_confidence` | float | yes | | lowest confidence of the OCR words at the value's location |
| `bbox_json` | JSON | yes | | `{"page": 1, "boxes": [[x0, y0, x1, y1], …]}`, 0–1 relative to the page |
| `grounded` | boolean | yes | | value matches the OCR text; null when not checked (empty, carried-down date, `row_type`) |
| `validation_flags_json` | JSON | no | | why it needs review: `[{"code", "detail"}]`; codes as in `review_tasks.reasons_json` |
| `needs_review` | boolean | no | | true when any flag is set |
| `human_edited` | boolean | no | | the reviewer changed this value |
| `reviewed_at` | datetime (UTC) | yes | | when the document was confirmed; set on all its values |

## Planned tables

Columns are from [design.md §3](design.md#3-data-model); types and keys are settled when each table is implemented, and this section then moves up to "Implemented tables".

| Table | Milestone | Columns | Keys and constraints |
|---|---|---|---|
| `accounts` | M5 | `id`, `account_key`, `hmac_key_version`, `account_number_masked`, `owner_name_masked`, `bank_name`, `created_at` | UNIQUE `account_key` (HMAC of the normalized account number) |
| `transactions` | M5 | `id`, `account_id`, `document_id`, `txn_date`, `description`, `debit`, `credit`, `balance`, `row_index`, `txn_fingerprint` | FKs `account_id` (nullable), `document_id`; UNIQUE (`account_id`, `txn_fingerprint`), which does not apply to a null `account_id`; UNIQUE (`document_id`, `row_index`); `debit`/`credit` NOT NULL default 0 |
| `processing_events` | M6 | `id`, `document_id`, `stage`, `status`, `started_at`, `finished_at`, `duration_ms`, `detail_json` | FK `document_id` |
