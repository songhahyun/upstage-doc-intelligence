# Upstage API Notes — M0 Verification

Working document for milestone **M0**. It turns the **[VERIFY]** items in [`design.md`](design.md) into concrete checks. Fill in each *Finding*, link the evidence, then update `design.md` and remove the matching **[VERIFY]** marker.

| | |
|---|---|
| Branch | `chore/m0-api-verification` |
| Status | docs reviewed (2026-12-17); probes and fixtures pending |
| Done when | every item below is answered, fixtures are saved, and `design.md` has no remaining **[VERIFY]** markers |

Legend: ✅ confirmed in the official docs · 🔬 docs are silent or ambiguous, confirm with a probe and a fixture · ⚠️ differs from what `design.md` assumes.

## How to probe

1. Run the throwaway scripts in `scripts/` (`probe_classify.py`, `probe_ocr.py`, `probe_extract.py`; shared code in `_probe_common.py`) with 3–5 sample images, including at least one bank statement, for example `python scripts/probe_classify.py data/dataset/a.jpg data/dataset/b.jpg`. They read `UPSTAGE_API_KEY` from `.env`. The Classify and IE paths (`…/chat/completions`) are inferred from the OpenAI SDK `base_url`; confirm them on the first run.
2. Save raw responses to `data/fixtures/upstage/<api>_<sample>.json` (gitignored: they hold names and account numbers). Tests that need a fixture in CI get a redacted copy under `backend/tests/fixtures/`.
3. Before committing fixtures: check the dataset license, make sure no personal data from a real person is included, and confirm no API key appears in any saved file or script.
4. Record the answers below. Each answer needs a fixture path or a docs link as evidence.

---

## 1. Document Classify

- [x] Endpoint and request format (file upload vs. URL, content type)
- [x] How the four labels (`invoice`, `receipt`, `passport`, `bank_statement`) are declared
- [x] Response: label field, **confidence field** (name, range 0–1 or other)
- [x] Behavior for an unrelated image (what comes back instead of a label) — `others` for documents, **HTTP 400** for an image with no text (probed 2026-12-21)

**Finding:**
- ✅ OpenAI Chat Completions compatible. Base URL `https://api.upstage.ai/v1/document-classification`, model `document-classify` (alias of `document-classify-261113`; `document-classify-nightly` also exists). With the OpenAI SDK: `client.chat.completions.create(...)` → `POST {base}/chat/completions`.
- ✅ The file is **not** multipart: it goes in `messages[].content` as `{"type": "image_url", "image_url": {"url": "data:application/octet-stream;base64,<…>"}}` (a URL also works).
- ✅ Labels are declared in `response_format`:
  ```json
  {"type": "json_schema", "json_schema": {"name": "document-classify", "schema": {"type": "string", "oneOf": [
    {"const": "invoice", "description": "…"}, {"const": "receipt", "description": "…"},
    {"const": "passport", "description": "…"}, {"const": "bank_statement", "description": "…"},
    {"const": "others", "description": "Other"}]}}}
  ```
  1–1000 classes; duplicate names are ignored. Each `description` is a natural-language hint, so wording matters.
- ✅ Response: the label is in `choices[0].message.content` (for example `"invoice"`). The confidence is in `choices[0].message.tool_calls[0].function.arguments` (tool name `additional_values`): `{"document_type": {"_value": "invoice", "confidence_score": 1.0}}`. The docs give a range of **0–1**. `usage` reports tokens only (`prompt_tokens`, `completion_tokens`, `total_tokens`); there is no page count.
- No-match behavior is not documented: the model "returns the class with the highest score". The docs' examples add an `others` class, and so does this project (decision table).
- ✅ Probe with unrelated images (`data/probe_images/others/`, Wikimedia Commons, sources in `SOURCES.txt`; 2026-12-21). All nine probe images and their results: [m0-probe-report.md](m0-probe-report.md).

  | Image | Result | `confidence_score` | `prompt_tokens` |
  |---|---|---|---|
  | cat photo | **HTTP 400** `invalid_request_error`: `[Input Error] No text elements were detected in the input file.` | — | — |
  | handwritten menu on a chalkboard | `others` | 0.95 (`high`) | 814 |
  | business card | `others` | 0.95 (`high`) | 616 |
  | Greek electricity bill | `invoice` | 0.94 (`high`) | 3,070 |

  - Classify reads the text first: an image **without text is rejected with 400, not labeled**. The client must handle this error as an outcome, not as a failed call to retry (4xx is not retried anyway).
  - Documents outside the four types go to `others` with high confidence (0.95), above `τ_cls = 0.90`, so routing `others` to review **must not depend on `τ_cls`** (design F2 already reviews `others` regardless of confidence).
  - A utility bill becomes `invoice` (0.94). For this pipeline that ends in `DONE_UNSUPPORTED`, which is harmless; only a false `bank_statement` would cost OCR and IE calls, and none appeared.
  - `prompt_tokens` grows with the amount of text (616 to 3,070); billing is per page, so cost does not change.
  - In every Classify fixture `tool_calls[0].function.arguments` is a **JSON object**, while Information Extract returns it as a **JSON string**. Parse both.
- Limits: synchronous only; JPEG, PNG, BMP, PDF, TIFF, HEIC, DOCX, PPTX, XLSX, HWP, HWPX; 50 MB; pages after the first 100 are dropped silently; 200 M pixels per page; 100 RPM.

**Evidence:** [Document classification](https://console.upstage.ai/docs/capabilities/classify/document-classification), [Model: document-classify](https://console.upstage.ai/docs/models/document-classify). Fixtures: `data/fixtures/upstage/classify_*.json` (5 samples, 2026-12-18): all five labels correct, `confidence_score` 0.98–0.99, plus an undocumented `"confidence": "high"`; the `…/chat/completions` path works.
**Design impact:** F2 threshold routing (`τ_cls`), `classification_policy.py`. A numeric 0–1 confidence exists, so `τ_cls` routing works as designed. The client must read `tool_calls[0].function.arguments`, which is an object for Classify (a string for IE; accept both). An image without text returns HTTP 400; see the decision table.

## 2. Information Extract

- [x] Request format: how the schema is declared (field names, types, nested arrays for `transactions[]`)
- [x] Allowed values of `location_granularity`; exact location format at word level (page, bounding box shape, units)
- [x] Locations for **nested array cells** (each transaction's date, description, debit, credit, balance), or only for the row, or none — per cell, through `word_coordinates` only (probed 2026-12-18)
- [x] Per-field **confidence**: returned for document-level fields? ⚠️ `high`/`low` only, threshold undisclosed; for nested cells? yes, per cell (probed)
- [x] Behavior when a field is absent from the image (null, empty, omitted) — `""` for strings, `0` for numbers, never omitted (probed)

**Finding:**
- ✅ OpenAI Chat Completions compatible. Sync: base URL `https://api.upstage.ai/v1/information-extraction`, model `information-extract` (alias of `information-extract-261113`). The file goes in `messages` as a base64 data URL, the same way as Classify. Result: `choices[0].message.content`, a JSON string that "strictly follows the user input schema".
- ✅ Async: `POST /v1/information-extraction/async` (multipart: `model`, `schema`, `documents`) → `job_id`; poll `GET /v1/information-extraction/jobs/{job_id}?with_result=true` every 5–10 s. Statuses: `CREATED`, `IN_PROGRESS`, `PARTIALLY_COMPLETED`, `COMPLETED`, `FAILED`, `CANCELED`.
- ✅ Schema: `response_format = {"type": "json_schema", "json_schema": {"name": "<≤64 chars>", "schema": {…}}}` in JSON Schema syntax. Types: string, number, integer, boolean, array, object. The root is `object`. First-level properties must be string, integer, number or array (**no object at the first level**). Arrays need `items`; **arrays of arrays are not allowed**; an array of objects represents a table, so `transactions: {type: array, items: {type: object, properties: {date, description, debit, credit, balance}}}` fits. Sync limits: 100 object properties and 15,000 characters. Async limits: 5,000 properties and 120,000 characters.
- ✅ Locations: `extra_body={"location": true, "location_granularity": "element" | "word" | "all"}` (default `element`). They come back in `tool_calls[0].function.arguments` (tool `additional_values`), for example `{"bank_name": {"_value": "…", "page": 1, "coordinates": [{"x": 0.07, "y": 0.148}, …4 points]}}`.
  - `element`: "the coordinates of the entire HTML element (e.g., a table cell, a paragraph) containing the extracted value". Key: `coordinates` (one 4-point box).
  - `word`: "the word-level coordinates of the specific words referenced by the extracted value". Key: `word_coordinates` (a list of 4-point boxes, one per word). The prose says `word` also includes `coordinates`, but the example shows only `word_coordinates`; the fixture will settle this.
  - `all`: both `coordinates` and `word_coordinates`.
  - Coordinates are "relative values (0.0 to 1.0) based on the page size". 🔬 The docs do not state the origin, the point order (the example reads top-left, top-right, bottom-right, bottom-left) or whether `page` is 1-based.
- ✅ Probe results (`data/fixtures/upstage/extract_*.json`, 2 statements, `location_granularity=all`, `confidence=true`):
  - Shape: `additional_values` (a JSON **string** in `tool_calls[0].function.arguments`) mirrors the schema: `"transactions": [{"date": {"_value", "confidence", "page", "coordinates", "word_coordinates"}, …}, …]`. Every cell gets its own entry.
  - ⚠️ **`coordinates` is the enclosing layout element, not the cell**: for table cells it is the whole table (75 cells share 2–3 boxes), for header fields the whole header block. It is 18–469× the area of the word boxes. Correction to the reading above.
  - **`word_coordinates` is exact**: the OCR words inside each word box are exactly the extracted value (`AHMAD MUSTAPHA DAFER`, `1,000,000,000.00`). Use it for highlights and grounding.
  - A value that is not printed (blank cell, empty string) has no word boxes, `page: -1` or an unrelated element box.
  - A value printed twice can get a word box at each place: HSBC debits `102,000,000` and `200,000.00` also appear in the description column, and both boxes came back. Grounding (`docflow.domain.grounding`) counts a value as grounded when each box holds the whole value; a joined value read from one box (the HSBC `deposit_amount`) stays a mismatch.
  - IE word boxes equal OCR pixel boxes divided by the page width/height within 0.0005: one coordinate system after normalizing.
  - Blank cells come back as `0` with a `number` type and as `""` with a `string` type; fields are never omitted. **Amounts are now `string`** in the schema (decision table).
  - The response has an undocumented top-level `split_page_ranges` and no page count.
  - Errors the probe surfaced: HSBC `deposit_amount` 608,201,000 (`low`) while its word box points at the printed `€90,000,000`, so a grounding check catches it; a `Paid In` amount read as a debit (`high`) because the description says "Withdrawal…Cash Debit", which only the running-balance check catches; summary rows (B/F, End balance) returned as transaction rows.
- ⚠️ Confidence: `extra_body={"confidence": true}` returns `"confidence": "high" | "low"`, which is **categorical, not a number**. The threshold behind it is **not disclosed** ("Confidence is subjective to the model … should be used just as a heuristic"), so users cannot tune it. Probed: nested cells get a confidence, and `confidence` and `location` combine in one request. Of 130 cells all were `high`, including a wrong one; one top-level field was `low` and wrong.
- 🔬 Absent fields: not documented.
- Modes: `mode: "standard"` (default) or `"enhanced"` (Beta, costs more). An auto mode appears on the price page only.
- ⚠️ Probed `enhanced` once on statement `178d2c77` (transactions over several lines), 2027-01-02 01:08:41 (UTC+09:00), 20.0 s, one billed page (about $0.06):
  - It **does not support word locations**: `location_granularity: "word"` gives HTTP 400 ("supports only 'element'"). Highlights and F4 rules 2, 3 and 9 need word locations.
  - Same row errors as `standard`: all amounts right, but rows 16–19 shifted and merged and rows 22–23 split in the same way. Fewer of these values were marked `low` (1 description instead of 4).
  - One statement and one call, so this says nothing about other layouts.
- Limits (sync): 100 pages, 50 MB, 200 M pixels per page; 1 RPS (async: 2 RPS, 1,000 pages per document, 20 documents per job). `usage` reports tokens only; there is no page count.
- Schema generation: `POST /v1/information-extraction/schema-generation` (up to 3 sample files). Useful for drafting the bank-statement schema.

**Evidence:** [Universal extraction](https://console.upstage.ai/docs/capabilities/information-extraction/universal-information-extraction), [Writing a schema](https://console.upstage.ai/docs/capabilities/extract/writing-a-schema), [Location coordinates](https://console.upstage.ai/docs/capabilities/extract/location-coordinates), [Confidence](https://console.upstage.ai/docs/capabilities/extract/confidence), [Async](https://console.upstage.ai/docs/capabilities/extract/universal-extraction-async). Fixtures: `data/fixtures/upstage/extract_*.json` (2 statements, 2026-12-18, `number` amounts; re-probe with the `string` schema).
**Design impact:** F3 `ExtractionResult`, F4 rules 1–3, F5 highlight granularity.
- ⚠️ F4 rule 1 (`ie_confidence < τ_ie`) cannot work as written, because there is no number to compare and the model's own cut-off is hidden. See the decision table.
- F5 can highlight each transaction cell, as designed; the row-level fallback is not needed. Use **`word_coordinates`** for both the highlight and the F4 grounding match; `coordinates` (the enclosing block) is context at most. `location_granularity=word` is enough.
- ⚠️ The schema must keep document-level fields flat at the first level; there can be no top-level `account: {…}` object.

## 3. Document OCR

- [x] Word-level text, confidence, bounding box format
- [x] **Coordinate system compared with Information Extract locations** (same origin, same units, same page size?) ⚠️
- [x] Reading order and how words are grouped (lines/blocks) — row by row, top to bottom and left to right; no lines or blocks (checked on fixtures 2026-12-21)

**Finding:**
- ✅ `POST https://api.upstage.ai/v1/document-digitization`, `Authorization: Bearer <key>`, **multipart/form-data**: `model=ocr` (alias of `ocr-260930`), `document=<file>`, optional `schema` (`clova` | `google`). 3 RPS.
- ✅ Response: `apiVersion`, `confidence`, `metadata.pages[] {page, width, height}`, `mimeType`, `modelVersion`, **`numBilledPages`**, `pages[] {id, text, confidence, width, height, words[]}`, `stored`, `text`. Each word has `{id, text, confidence, boundingBox.vertices[4 × {x, y}]}`.
- ⚠️ Coordinates: the docs do not state units, but the example (x up to 749 on a page `width` of 786) indicates **pixels**. IE uses **0–1 relative** coordinates, so the two systems differ. Normalize OCR with `x / pages[i].width` and `y / pages[i].height` (the fallback in this document). 🔬 Confirm with a fixture that both APIs see the same page size, especially for EXIF-rotated JPEGs.
- ✅ There are no line or block arrays, only `words[]` with sequential ids. The docs do not define reading order, but in both fixtures (247 and 204 words) every step goes right on the same line or down to a later line: reading order, row by row. Grounding does not depend on it anyway: it picks the words inside each IE box and sorts them by x (`docflow.domain.grounding.words_in`).
- Formats: JPEG, PNG, BMP, TIFF, HEIC, PDF, DOCX, PPTX, XLSX, HWP, HWPX (the requirements page also lists WEBP, DOC, XLS and others, and the two pages disagree). 100 MB; sync 100 pages (413 beyond that).
- Related: Document Parse (same URL, `model=document-parse`) returns 0–1 `coordinates` per element and optional words (`words=true`). Use it only if OCR grouping turns out to be insufficient.

**Evidence:** [Document OCR](https://console.upstage.ai/docs/capabilities/parse/document-ocr), [API reference: Document OCR](https://console.upstage.ai/api/parse/document-ocr), [Model: document-ocr](https://console.upstage.ai/docs/models/document-ocr). Fixtures: `data/fixtures/upstage/ocr_*.json` (2 statements, 2026-12-18): pixel coordinates confirmed (`numBilledPages` 1; `pages[].id` is 0-based while IE `page` is 1-based).
**Design impact:** F4 grounding check (matching OCR words inside an IE box), F5 overlay rendering. A coordinate adapter module is required.

## 4. Billing and usage

- [x] Do responses report **billed pages** (field name)? (OCR only)
- [x] Does any usage/billing **query API** exist (console docs, API reference)?
- [x] In automatic Standard/Enhanced mode, is the **applied tier** reported? (Parse only)
- [x] Current per-page rates for the endpoint/plan actually used; update `config/pricing.yaml` (`version`, `as_of`) — Document AI and Solar rates confirmed (2026-12-21)

**Finding:**
- ✅ OCR: `numBilledPages`. ⚠️ Classify and IE: only token `usage` (`prompt_tokens`, `completion_tokens`, `total_tokens`), with **no page count**. Use the input page count (fallback), capped at 100 for sync calls.
- ✅ No usage/billing query API was found in the docs. Per-key usage and invoices are console features. Every response carries `X-Upstage-RateLimit-{Limit,Remaining,Reset,Interval}-{Requests,Tokens,Pages}` headers (rate limits, not cost). A `429` adds `X-Upstage-RateLimit-Retry-After-{Requests,Tokens,Pages}` for each limit that was exceeded: the Unix time in seconds from which a retry is allowed.
- Applied tier: Document Parse reports `usage: {pages, standard: [..], enhanced: [..]}`. IE in auto mode: not documented 🔬. If the project calls IE in `standard` mode explicitly, the tier is known and no range is needed.
- ✅ Rates (https://www.upstage.ai/pricing, USD per page, excluding 10% VAT, read 2026-12-17): OCR 0.0015 · Classify 0.004 · IE Standard 0.04 / Enhanced 0.06 · Parse Standard 0.01 / Enhanced 0.03. These match `config/pricing.yaml`. Note: its `source_url` is `/pricing/api`, while the page that renders is `/pricing`.

**Evidence:** [Pricing](https://www.upstage.ai/pricing), [Rate limits](https://console.upstage.ai/docs/guides/rate-limits), [API reference: Document OCR](https://console.upstage.ai/api/parse/document-ocr).
**Design impact:** F8 `CostProvider`, `api_calls` columns, cost range display. `pages_billed` comes from the response for OCR and from the input page count for Classify and IE.

## 5. Solar

- [x] Model name to use and whether it is still available (the model lineup changes) — `solar-mini-4-5` (see Decisions)
- [x] Endpoint and request format (OpenAI-compatible chat or other)
- [x] `usage` token counts in the response (field names)
- [x] Current token rates; update `config/pricing.yaml` and `SOLAR_MODEL` — confirmed 2026-12-21

**Finding:**
- ✅ Aliases available now: `solar-pro-4` (→ `solar-pro-4-260806`), `solar-mini-4-5` (→ `solar-mini-4-5-261203`), `solar-pro-4-contributor`, `syn-pro`. `solar-mini-4` and `solar-mini-4-5-preview` have been routed to `solar-mini-4-5` since 2026-12-03 and **end on 2026-12-30 (KST)**. Do not use them. Prefer aliases to snapshot names.
- ✅ OpenAI compatible: `base_url=https://api.upstage.ai/v1`, `client.chat.completions.create(model=…)`. Solar Pro 4 has reasoning off by default (`reasoning_effort` turns it on). (The rate-limit page still shows the old `/v1/solar/chat/completions` path; ignore it.)
- ✅ `usage.prompt_tokens`, `usage.completion_tokens` (includes reasoning tokens), `usage.total_tokens`, `usage.prompt_tokens_details.cached_tokens`, `usage.completion_tokens_details.reasoning_tokens`. Response `model` gives the exact snapshot.
- ✅ Rates (per 1M tokens, excluding VAT): Mini 4.5 at **0.10 in / 0.40 out** (list price; a 70% promo, 0.03 / 0.12, runs until 2027-01-06 UTC). Pro 4 shows 0.30 / 1.20, and a dated schedule lists 0.15 / 0.60 from 2026-11-23; this project does not use Pro 4. Confirmed 2026-12-21: `pricing.yaml` keeps the Mini 4.5 list price.
- Limits: 100 RPM and 250,000 TPM for both aliases.

**Evidence:** [Chat](https://console.upstage.ai/docs/capabilities/generate/chat), [Models](https://console.upstage.ai/docs/models), [Pricing](https://www.upstage.ai/pricing).
**Design impact:** F9 narrative client, F8 token cost.

## 6. Dataset (`nn-auto-bench-ds`)

- [x] Where and how to download it; license terms for committing samples ⚠️
- [x] Count per category; are ground-truth labels available? (fields yes, tables no)
- [x] Bank statements: which fields are printed (owner, account number, balance, deposit amount, bank name, transaction table)? — all 32 checked (2026-12-21), [bank-statement-survey.md](bank-statement-survey.md)
- [x] Are transaction tables present, and in which order (oldest first or newest first)? — 28 of 29 unique have a table: 22 oldest first, 5 newest first, 1 unsorted
- [x] Image quality range (resolution, skew, handwriting) that the thresholds must handle — 453 to 2066 px wide; 13 clean renders, 7 screenshots, 3 textured, 2 phone photos, 3 templates, 1 annotated

**Finding:**
- Hugging Face `nanonets/nn-auto-bench-ds`, `load_dataset("nanonets/nn-auto-bench-ds")`, one `train` split, about 713 MB, 1K–10K rows (the card summary says about 1,000 documents). Languages: English, German, Arabic. The web viewer is broken (`ArrowNotImplementedError`), so inspect files locally.
- Columns: `image_path`, `image`, `content`, `accepted` (ground truth: `{"fields": {<name>: {"value": …}}}`), `Queried_labels`, `Queried_col_headers`, `ctx_1*` (a context example). Line items appear as tables (`items_description`, `unit_price`, …).
- ⚠️ License: the card says **MIT**, but it aggregates upstream sets (RVL-CDIP Invoice, FATURA, German Invoices, Personal Financial Dataset for India, Find It Again, generated and synthetic passports) whose own terms are not stated. Do not assume MIT covers the images. Passports appear synthetic; real-vs-synthetic status for the other sources is not stated.
- ✅ `metadata.jsonl` (3.9 MB, 1,000 rows) holds every label without the images. There is no category column; inferring it from `Queried_labels` (a Python-literal string) gives **invoice 492, receipt 459, bank_statement 32, passport 17**. Only 32 statements limits how far thresholds can be tuned on this dataset.
- ✅ `accepted.tables` is empty in **all 1,000 rows**: there are no transaction labels, so transactions must be labeled by hand (`evals/LABELING.md`).
- Statement field labels (count out of 32): `bank_name` 28, `account_number` 26, `statement_period` 24, `account_name` 22, `closing_balance` 17, … There is no deposit-total label. Labels contain OCR slips (`lakovos` for `Iakovos`); treat them as drafts.
- Some images appear only as a context example (`ctx_1_image_path`) of another row, for example sample `00898408`.
- ✅ All 32 statements checked by eye (2026-12-21); details per image in [bank-statement-survey.md](bank-statement-survey.md). 32 rows are **31 unique files** (`a7f749a2` = `bdb93cbc`) and **29 unique documents** (one RBS statement rendered three times). Of 29: owner printed 18, account number 19 (+2 masked), closing balance 17, deposit total 14, bank name 25, all three required fields 13. Order: 22 oldest first, 5 newest first, 1 unsorted, 1 blank template. Placeholders (3), redactions (2), a direction shown only by color (1) and later pages (2) are present.
- Two sample statements (`00898408`, `2a28148b`): transaction tables are present, **oldest first**, with summary rows (B/F, Start, End balance). Amounts mix separators (`3.240.000.000.00`, `502.941.139`), and dates are sometimes printed **without a year** (`1 Sept.`). The HSBC sample is internally inconsistent, as printed: the 19 Nov balance breaks the running balance (1 of 8 steps), and its summary box disagrees with the table (start balance, paid-in total) and has no end balance. Low resolution makes `60.000.00` look like `60.000.000`. Resolved: `Transaction.date` is now `PartialDate` (`domain/partial_date.py`), which holds `YYYY-MM-DD` or a yearless `--MM-DD` and keeps existing fingerprints for full dates. Resolving a missing year from the statement period is left for later.
- The Upstage cookbook does not reference this dataset.

**Evidence:** [Dataset card](https://huggingface.co/datasets/nanonets/nn-auto-bench-ds).
**Design impact:** required fields, `deposit_amount` meaning, reconciliation order handling, evals ground truth.

---

## Decisions to record

| Decision | Options | Decision | Rationale |
|---|---|---|---|
| `deposit_amount` meaning | total deposits in the statement period / a single deposit / drop the field | **printed total of deposits for the period**; review if it differs from the sum of credits (2026-12-18) | samples print it (`Payments In`, `Paid in`) but one disagrees with its own table; keep what is printed and let a validator (`check_deposit_total`) catch the conflict |
| Messy documents in evals (new) | drop them / keep and tag | **keep and tag** (`quality_flags`, `expected_review`; 2026-12-18) | catching inconsistent documents is the gate's job; report `clean` and per-flag slices beside `all`; exclude only when the true values cannot be read, and report the count |
| `bank_name` in the account key | exclude (default) / include | **exclude**; the key is the HMAC of the normalized account number only; `bank_name` is still stored on `accounts` as a plain field (2026-12-21) | it is not always there: labeled in 28 of 32 statements, and eval run `second` returned it empty; a missing or misread bank name would split one account into two keys; revisit only if two banks' account numbers collide |
| Required fields (force review if missing) | `owner_name`, `account_number`, `balance` (default) + others | **`owner_name`, `account_number`, `balance`** for now (2026-12-21) | add a field only if checking the whole dataset (all 32 statements, after dedupe) shows it is printed reliably |
| Masked account number (new) | treat as missing → review / use it as printed | **treat as missing → review** (2026-12-21) | 2 of 29 statements print it masked (`•••••••1234`, `XXXXXXXX1284`); two masked numbers with the same last digits would share one account key ([survey](bank-statement-survey.md)) |
| Classify 400 "No text elements" (new) | `FAILED` (`error_code = no_text`) / `others` → classification review / `DONE_UNSUPPORTED` | **classification review**, with reason `no_text`; not counted as a failed call (2026-12-21) | probe 2026-12-21: a photo without text is rejected, not labeled; the API worked as intended, so counting it as a failed call would lower the API success rate |
| Initial thresholds | `τ_cls`, `τ_ie`, `τ_ocr` (defaults 0.90 / 0.90 / 0.85) | **`τ_cls = 0.90`, `τ_ocr = 0.90`**; no `τ_ie` (2026-12-21) | starting values, to be tuned with the M8 threshold sweep; `τ_ie` has no numeric input (§2) |
| IE confidence gate (new) | `confidence == "low"` → review / ignore IE confidence, rely on OCR + grounding | **`"low"` → review**; drop `τ_ie` / `TAU_IE` (2026-12-17) | IE returns `high`/`low` only and its threshold is undisclosed; OCR confidence and grounding stay as the tunable signals |
| `others` class in Classify (new) | add `others` → route to classification review / four labels only, rely on `τ_cls` | **add `others`** → `classification` review (2026-12-17) | no-match behavior is undocumented; the official examples use `others` |
| Solar model (new) | `solar-mini-4-5` / `solar-pro-4` | **`solar-mini-4-5`** (2026-12-17) | cheapest current model; enough for a narrative; `solar-mini-4` ends 2026-12-30 |
| IE mode (new) | `standard` fixed / `enhanced` / auto | **`standard` fixed**, sent explicitly as `mode: "standard"` (2026-12-21; confirmed 2027-01-02, see the `enhanced` probe in §2) | fixed `standard` makes cost exact; IE does not report the applied tier in auto mode, so no cost range is needed; `enhanced` is Beta and costs 1.5× |
| Balance rows in `transactions[]` (new) | exclude them / keep them with a row type | **keep, with `row_type` `opening` / `transaction` / `closing`** (2026-12-19) | the model returns them anyway; the opening row lets the running-balance check cover the first movement; only `transaction` rows are persisted |
| Balance rows built from a summary (new) | keep / schema wording / wording and a position check | **wording and a position check, plus the optional field `opening_balance`** (2027-01-02) | in 2 of 6 stored statements IE had made 3 rows from a summary box; see the comparison below |
| IE amount type (new) | `number` / `["number","null"]` / `string` | **`string`, as printed** (2026-12-19) | `number` turns blank cells into `0`; the printed text is what grounding compares with OCR; parsing is ours (`normalize_amount`) |
| IE `low` on an empty optional field (new) | review / no review | **no review**; required fields are reviewed when empty anyway (2026-12-19) | eval run `second`: a correctly empty `bank_name` came back `low` and sent a consistent statement to review |

### Schema change: `opening_balance` and balance rows

The six uploaded statements were extracted again with the new schema, once each, in `standard` mode (2027-01-02 01:32:01 – 01:32:30, UTC+09:00, about $0.24). Raw responses: `data/eval_runs/opening-balance/raw/` (not in git).

| Statement | Rows before → after | `opening_balance` | Other differences |
|---|---|---|---|
| `d1243862` | 28 → 26: Opening and Closing Balance, both from the summary, are gone | `723,519.00` | same 7 transaction balances flagged; the gap of +14,253.94 is now on `balance` |
| `178d2c77` | 24 → 23: End balance from the summary is gone | `£603.84` | the gap of +484.07 is now on `balance`; the shifted rows are the same |
| `e48345c0` | 10 → 10 | `$35.00` (also an opening row in the table) | none |
| `eb2c4fab` | 19 → 19 | `£1803.90` (also an opening row in the table) | none |
| `f0bf7427` | 11 → 11 | empty | 5 descriptions read differently (hard to read photo); `low` values 10 → 20 |
| `d8fd426d` | 7 → 7 | empty | `balance` `1707 30` → empty; `low` values 2 → 13. Needs review either way |

- The wording alone removed all three rows, so the position check had nothing to drop. On the **old** responses it picks exactly these three rows and keeps the balance rows inside the tables.
- No transaction was added or lost, and no amount, date or transaction balance changed.
- One run each: the differences in `f0bf7427` and `d8fd426d` may come from the new wording or from normal variation between runs.

## Fallbacks if something is not available

| If this is missing | Then | Status (docs, 2026-12-17) |
|---|---|---|
| Locations for nested transaction cells | Highlight at **row level**; keep word-level highlights for document-level fields; update F5 and the review UI scope | not needed: per-cell `word_coordinates` (probed) |
| Per-field IE confidence for nested cells | Gate transaction cells on OCR word confidence + grounding + balance reconciliation only | not needed: returned per cell (probed), but weak: a wrong cell was `high` |
| IE and OCR coordinates differ | Normalize both to a page-relative scale in one adapter module before matching | **applies**: IE 0–1, OCR pixels |
| Classify confidence is not returned | Revisit F2: there is no threshold to route on; consider a different routing signal before building F2 | not needed: `confidence_score` 0–1 |
| Billed pages in responses | Use the input page count | **applies** to Classify and IE |
| Applied tier in auto mode | Store a min–max cost range and label it *estimated* | avoid by calling IE in `standard` mode |
| Usage/billing query API | Keep the proxy; add `UpstageBillingProvider` later if one appears | **applies**: none found |
| Solar `usage` tokens | Approximate by text length and mark the cost *estimated* | not needed: `usage` present |

## Exit checklist

- [x] All six sections answered with evidence (2026-12-21)
- [x] Fixtures saved and reviewed for secrets and personal data — 9 files in `data/fixtures/upstage/` (2026-12-21): no API key or auth header; they hold the dataset's printed names and account numbers, so they stay local (`data/` is gitignored); commit only masked copies for tests
- [x] Decisions table filled (2026-12-21)
- [x] `config/pricing.yaml` and `.env.example` updated (2026-12-21)
- [x] `design.md` updated; section 8 replaced by a link to this file; no **[VERIFY]** left
- [ ] PR merged into `dev`
