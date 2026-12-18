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
2. Save raw responses to `backend/tests/fixtures/upstage/<api>_<sample>.json`. These become the fixtures for all later tests.
3. Before committing fixtures: check the dataset license, make sure no personal data from a real person is included, and confirm no API key appears in any saved file or script.
4. Record the answers below. Each answer needs a fixture path or a docs link as evidence.

---

## 1. Document Classify

- [x] Endpoint and request format (file upload vs. URL, content type)
- [x] How the four labels (`invoice`, `receipt`, `passport`, `bank_statement`) are declared
- [x] Response: label field, **confidence field** (name, range 0–1 or other)
- [ ] Behavior for an unrelated image (what comes back instead of a label) 🔬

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
- 🔬 No-match behavior is **not documented**: the model "returns the class with the highest score". The docs' examples add an `others` class. ⚠️ `design.md` lists four labels only; see the decision table.
- Limits: synchronous only; JPEG, PNG, BMP, PDF, TIFF, HEIC, DOCX, PPTX, XLSX, HWP, HWPX; 50 MB; pages after the first 100 are dropped silently; 200 M pixels per page; 100 RPM.

**Evidence:** [Document classification](https://console.upstage.ai/docs/capabilities/classify/document-classification), [Model: document-classify](https://console.upstage.ai/docs/models/document-classify). Fixtures: pending.
**Design impact:** F2 threshold routing (`τ_cls`), `classification_policy.py`. A numeric 0–1 confidence exists, so `τ_cls` routing works as designed. The client must parse `tool_calls[0].function.arguments` (it is a JSON string in raw HTTP; check this in the fixture).

## 2. Information Extract

- [x] Request format: how the schema is declared (field names, types, nested arrays for `transactions[]`)
- [x] Allowed values of `location_granularity`; exact location format at word level (page, bounding box shape, units)
- [x] Locations for **nested array cells** (each transaction's date, description, debit, credit, balance), or only for the row, or none — per cell; exact JSON shape 🔬
- [x] Per-field **confidence**: returned for document-level fields? ⚠️ `high`/`low` only, threshold undisclosed; for nested cells? 🔬
- [ ] Behavior when a field is absent from the image (null, empty, omitted) 🔬

**Finding:**
- ✅ OpenAI Chat Completions compatible. Sync: base URL `https://api.upstage.ai/v1/information-extraction`, model `information-extract` (alias of `information-extract-261113`). The file goes in `messages` as a base64 data URL, the same way as Classify. Result: `choices[0].message.content`, a JSON string that "strictly follows the user input schema".
- ✅ Async: `POST /v1/information-extraction/async` (multipart: `model`, `schema`, `documents`) → `job_id`; poll `GET /v1/information-extraction/jobs/{job_id}?with_result=true` every 5–10 s. Statuses: `CREATED`, `IN_PROGRESS`, `PARTIALLY_COMPLETED`, `COMPLETED`, `FAILED`, `CANCELED`.
- ✅ Schema: `response_format = {"type": "json_schema", "json_schema": {"name": "<≤64 chars>", "schema": {…}}}` in JSON Schema syntax. Types: string, number, integer, boolean, array, object. The root is `object`. First-level properties must be string, integer, number or array (**no object at the first level**). Arrays need `items`; **arrays of arrays are not allowed**; an array of objects represents a table, so `transactions: {type: array, items: {type: object, properties: {date, description, debit, credit, balance}}}` fits. Sync limits: 100 object properties and 15,000 characters. Async limits: 5,000 properties and 120,000 characters.
- ✅ Locations: `extra_body={"location": true, "location_granularity": "element" | "word" | "all"}` (default `element`). They come back in `tool_calls[0].function.arguments` (tool `additional_values`), for example `{"bank_name": {"_value": "…", "page": 1, "coordinates": [{"x": 0.07, "y": 0.148}, …4 points]}}`.
  - `element`: "the coordinates of the entire HTML element (e.g., a table cell, a paragraph) containing the extracted value". Key: `coordinates` (one 4-point box).
  - `word`: "the word-level coordinates of the specific words referenced by the extracted value". Key: `word_coordinates` (a list of 4-point boxes, one per word). The prose says `word` also includes `coordinates`, but the example shows only `word_coordinates`; the fixture will settle this.
  - `all`: both `coordinates` and `word_coordinates`.
  - Coordinates are "relative values (0.0 to 1.0) based on the page size". 🔬 The docs do not state the origin, the point order (the example reads top-left, top-right, bottom-right, bottom-left) or whether `page` is 1-based.
- ✅ Locations for values **inside `transactions[]`** are given **per cell** (date, description, debit, credit, balance each get their own location): `element` mode covers table cells, and the docs' visualization code walks lists inside `additional_values` recursively. 🔬 The page has no array example, so the exact shape (assumed: `"transactions": [{"date": {"_value", "page", "coordinates", "word_coordinates"}, …}, …]`) must be confirmed with `probe_extract.py`.
- ⚠️ Confidence: `extra_body={"confidence": true}` returns `"confidence": "high" | "low"`, which is **categorical, not a number**. The threshold behind it is **not disclosed** ("Confidence is subjective to the model … should be used just as a heuristic"), so users cannot tune it. Whether nested cells get a confidence, and whether `confidence` and `location` can be combined in one request, is not documented 🔬.
- 🔬 Absent fields: not documented.
- Modes: `mode: "standard"` (default) or `"enhanced"` (Beta, costs more). An auto mode appears on the price page only.
- Limits (sync): 100 pages, 50 MB, 200 M pixels per page; 1 RPS (async: 2 RPS, 1,000 pages per document, 20 documents per job). `usage` reports tokens only; there is no page count.
- Schema generation: `POST /v1/information-extraction/schema-generation` (up to 3 sample files). Useful for drafting the bank-statement schema.

**Evidence:** [Universal extraction](https://console.upstage.ai/docs/capabilities/information-extraction/universal-information-extraction), [Writing a schema](https://console.upstage.ai/docs/capabilities/extract/writing-a-schema), [Location coordinates](https://console.upstage.ai/docs/capabilities/extract/location-coordinates), [Confidence](https://console.upstage.ai/docs/capabilities/extract/confidence), [Async](https://console.upstage.ai/docs/capabilities/extract/universal-extraction-async). Fixtures: pending.
**Design impact:** F3 `ExtractionResult`, F4 rules 1–3, F5 highlight granularity.
- ⚠️ F4 rule 1 (`ie_confidence < τ_ie`) cannot work as written, because there is no number to compare and the model's own cut-off is hidden. See the decision table.
- F5 can highlight each transaction cell, as designed; the row-level fallback is not needed. Use `location_granularity=all`: `coordinates` for the cell highlight, `word_coordinates` for the F4 grounding match against OCR words.
- ⚠️ The schema must keep document-level fields flat at the first level; there can be no top-level `account: {…}` object.

## 3. Document OCR

- [x] Word-level text, confidence, bounding box format
- [x] **Coordinate system compared with Information Extract locations** (same origin, same units, same page size?) ⚠️
- [ ] Reading order and how words are grouped (lines/blocks) 🔬

**Finding:**
- ✅ `POST https://api.upstage.ai/v1/document-digitization`, `Authorization: Bearer <key>`, **multipart/form-data**: `model=ocr` (alias of `ocr-260930`), `document=<file>`, optional `schema` (`clova` | `google`). 3 RPS.
- ✅ Response: `apiVersion`, `confidence`, `metadata.pages[] {page, width, height}`, `mimeType`, `modelVersion`, **`numBilledPages`**, `pages[] {id, text, confidence, width, height, words[]}`, `stored`, `text`. Each word has `{id, text, confidence, boundingBox.vertices[4 × {x, y}]}`.
- ⚠️ Coordinates: the docs do not state units, but the example (x up to 749 on a page `width` of 786) indicates **pixels**. IE uses **0–1 relative** coordinates, so the two systems differ. Normalize OCR with `x / pages[i].width` and `y / pages[i].height` (the fallback in this document). 🔬 Confirm with a fixture that both APIs see the same page size, especially for EXIF-rotated JPEGs.
- 🔬 There are no line or block arrays, only `words[]` with sequential ids. The docs do not define reading order.
- Formats: JPEG, PNG, BMP, TIFF, HEIC, PDF, DOCX, PPTX, XLSX, HWP, HWPX (the requirements page also lists WEBP, DOC, XLS and others, and the two pages disagree). 100 MB; sync 100 pages (413 beyond that).
- Related: Document Parse (same URL, `model=document-parse`) returns 0–1 `coordinates` per element and optional words (`words=true`). Use it only if OCR grouping turns out to be insufficient.

**Evidence:** [Document OCR](https://console.upstage.ai/docs/capabilities/parse/document-ocr), [API reference: Document OCR](https://console.upstage.ai/api/parse/document-ocr), [Model: document-ocr](https://console.upstage.ai/docs/models/document-ocr). Fixtures: pending.
**Design impact:** F4 grounding check (matching OCR words inside an IE box), F5 overlay rendering. A coordinate adapter module is required.

## 4. Billing and usage

- [x] Do responses report **billed pages** (field name)? (OCR only)
- [x] Does any usage/billing **query API** exist (console docs, API reference)?
- [x] In automatic Standard/Enhanced mode, is the **applied tier** reported? (Parse only)
- [ ] Current per-page rates for the endpoint/plan actually used; update `config/pricing.yaml` (`version`, `as_of`) — Document AI rates match; Solar is still open

**Finding:**
- ✅ OCR: `numBilledPages`. ⚠️ Classify and IE: only token `usage` (`prompt_tokens`, `completion_tokens`, `total_tokens`), with **no page count**. Use the input page count (fallback), capped at 100 for sync calls.
- ✅ No usage/billing query API was found in the docs. Per-key usage and invoices are console features. Every response carries `X-Upstage-RateLimit-{Limit,Remaining,Reset,Interval}-{Requests,Tokens,Pages}` headers (rate limits, not cost).
- Applied tier: Document Parse reports `usage: {pages, standard: [..], enhanced: [..]}`. IE in auto mode: not documented 🔬. If the project calls IE in `standard` mode explicitly, the tier is known and no range is needed.
- ✅ Rates (https://www.upstage.ai/pricing, USD per page, excluding 10% VAT, read 2026-12-17): OCR 0.0015 · Classify 0.004 · IE Standard 0.04 / Enhanced 0.06 · Parse Standard 0.01 / Enhanced 0.03. These match `config/pricing.yaml`. Note: its `source_url` is `/pricing/api`, while the page that renders is `/pricing`.

**Evidence:** [Pricing](https://www.upstage.ai/pricing), [Rate limits](https://console.upstage.ai/docs/guides/rate-limits), [API reference: Document OCR](https://console.upstage.ai/api/parse/document-ocr).
**Design impact:** F8 `CostProvider`, `api_calls` columns, cost range display. `pages_billed` comes from the response for OCR and from the input page count for Classify and IE.

## 5. Solar

- [ ] Model name to use and whether it is still available (the model lineup changes) — choose one (see Decisions)
- [x] Endpoint and request format (OpenAI-compatible chat or other)
- [x] `usage` token counts in the response (field names)
- [ ] Current token rates; update `config/pricing.yaml` and `SOLAR_MODEL` 🔬

**Finding:**
- ✅ Aliases available now: `solar-pro-4` (→ `solar-pro-4-260806`), `solar-mini-4-5` (→ `solar-mini-4-5-261203`), `solar-pro-4-contributor`, `syn-pro`. `solar-mini-4` and `solar-mini-4-5-preview` have been routed to `solar-mini-4-5` since 2026-12-03 and **end on 2026-12-30 (KST)**. Do not use them. Prefer aliases to snapshot names.
- ✅ OpenAI compatible: `base_url=https://api.upstage.ai/v1`, `client.chat.completions.create(model=…)`. Solar Pro 4 has reasoning off by default (`reasoning_effort` turns it on). (The rate-limit page still shows the old `/v1/solar/chat/completions` path; ignore it.)
- ✅ `usage.prompt_tokens`, `usage.completion_tokens` (includes reasoning tokens), `usage.total_tokens`, `usage.prompt_tokens_details.cached_tokens`, `usage.completion_tokens_details.reasoning_tokens`. Response `model` gives the exact snapshot.
- 🔬 Rates (per 1M tokens, excluding VAT): the page shows Pro 4 at 0.30 in / 1.20 out and Mini 4.5 at 0.10 / 0.40. But the page's dated schedule lists Pro 4 at **0.15 / 0.60 from 2026-11-23**, and Mini 4.5 has a 70% promo (0.03 / 0.12) until 2027-01-06 (UTC). The page contradicts itself; check the console billing page before filling `pricing.yaml`.
- Limits: 100 RPM and 250,000 TPM for both aliases.

**Evidence:** [Chat](https://console.upstage.ai/docs/capabilities/generate/chat), [Models](https://console.upstage.ai/docs/models), [Pricing](https://www.upstage.ai/pricing).
**Design impact:** F9 narrative client, F8 token cost.

## 6. Dataset (`nn-auto-bench-ds`)

- [x] Where and how to download it; license terms for committing samples ⚠️
- [ ] Count per category; are ground-truth labels available? (labels: yes; counts 🔬)
- [ ] Bank statements: which fields are printed (owner, account number, balance, deposit amount, bank name, transaction table)? 🔬
- [ ] Are transaction tables present, and in which order (oldest first or newest first)? 🔬
- [ ] Image quality range (resolution, skew, handwriting) that the thresholds must handle 🔬

**Finding:**
- Hugging Face `nanonets/nn-auto-bench-ds`, `load_dataset("nanonets/nn-auto-bench-ds")`, one `train` split, about 713 MB, 1K–10K rows (the card summary says about 1,000 documents). Languages: English, German, Arabic. The web viewer is broken (`ArrowNotImplementedError`), so inspect files locally.
- Columns: `image_path`, `image`, `content`, `accepted` (ground truth: `{"fields": {<name>: {"value": …}}}`), `Queried_labels`, `Queried_col_headers`, `ctx_1*` (a context example). Line items appear as tables (`items_description`, `unit_price`, …).
- ⚠️ License: the card says **MIT**, but it aggregates upstream sets (RVL-CDIP Invoice, FATURA, German Invoices, Personal Financial Dataset for India, Find It Again, generated and synthetic passports) whose own terms are not stated. Do not assume MIT covers the images. Passports appear synthetic; real-vs-synthetic status for the other sources is not stated.
- 🔬 Bank-statement presence, fields and per-category counts are not visible on the card. Download, then count by `Queried_labels` and inspect the statements (this is the `download_dataset.py` TODO).
- The Upstage cookbook does not reference this dataset.

**Evidence:** [Dataset card](https://huggingface.co/datasets/nanonets/nn-auto-bench-ds).
**Design impact:** required fields, `deposit_amount` meaning, reconciliation order handling, evals ground truth.

---

## Decisions to record

| Decision | Options | Decision | Rationale |
|---|---|---|---|
| `deposit_amount` meaning | total deposits in the statement period / a single deposit / drop the field | | after inspecting statements (§6) |
| `bank_name` in the account key | exclude (default) / include | | |
| Required fields (force review if missing) | `owner_name`, `account_number`, `balance` (default) + others | | |
| Initial thresholds | `τ_cls`, `τ_ie`, `τ_ocr` (defaults 0.90 / 0.90 / 0.85) | | `τ_ie` has no numeric input (§2) |
| IE confidence gate (new) | `confidence == "low"` → review / ignore IE confidence, rely on OCR + grounding | **`"low"` → review**; drop `τ_ie` / `TAU_IE` (2026-12-17) | IE returns `high`/`low` only and its threshold is undisclosed; OCR confidence and grounding stay as the tunable signals |
| `others` class in Classify (new) | add `others` → route to classification review / four labels only, rely on `τ_cls` | **add `others`** → `classification` review (2026-12-17) | no-match behavior is undocumented; the official examples use `others` |
| Solar model (new) | `solar-mini-4-5` / `solar-pro-4` | **`solar-mini-4-5`** (2026-12-17) | cheapest current model; enough for a narrative; `solar-mini-4` ends 2026-12-30 |
| IE mode (new) | `standard` fixed / `enhanced` / auto | | fixed `standard` makes cost exact |

## Fallbacks if something is not available

| If this is missing | Then | Status (docs, 2026-12-17) |
|---|---|---|
| Locations for nested transaction cells | Highlight at **row level**; keep word-level highlights for document-level fields; update F5 and the review UI scope | not needed: per-cell locations (shape to confirm in fixture) |
| Per-field IE confidence for nested cells | Gate transaction cells on OCR word confidence + grounding + balance reconciliation only | undocumented, probe |
| IE and OCR coordinates differ | Normalize both to a page-relative scale in one adapter module before matching | **applies**: IE 0–1, OCR pixels |
| Classify confidence is not returned | Revisit F2: there is no threshold to route on; consider a different routing signal before building F2 | not needed: `confidence_score` 0–1 |
| Billed pages in responses | Use the input page count | **applies** to Classify and IE |
| Applied tier in auto mode | Store a min–max cost range and label it *estimated* | avoid by calling IE in `standard` mode |
| Usage/billing query API | Keep the proxy; add `UpstageBillingProvider` later if one appears | **applies**: none found |
| Solar `usage` tokens | Approximate by text length and mark the cost *estimated* | not needed: `usage` present |

## Exit checklist

- [ ] All six sections answered with evidence (docs done; fixtures pending)
- [ ] Fixtures saved and reviewed for secrets and personal data
- [ ] Decisions table filled
- [ ] `config/pricing.yaml` and `.env.example` updated
- [ ] `design.md` updated; section 8 replaced by a link to this file; no **[VERIFY]** left
- [ ] PR merged into `dev`
