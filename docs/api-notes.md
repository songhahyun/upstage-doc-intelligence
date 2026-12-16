# Upstage API Notes — M0 Verification

Working document for milestone **M0**. It turns the **[VERIFY]** items in [`design.md`](design.md) into concrete checks. Fill in each *Finding*, link the evidence, then update `design.md` and remove the matching **[VERIFY]** marker.

| | |
|---|---|
| Branch | `chore/m0-api-verification` |
| Status | not started |
| Done when | every item below is answered, fixtures are saved, and `design.md` has no remaining **[VERIFY]** markers |

## How to probe

1. Write throwaway scripts in `scripts/` (`probe_classify.py`, `probe_ocr.py`, `probe_extract.py`) that call each API with 3–5 sample images, including at least one bank statement.
2. Save raw responses to `backend/tests/fixtures/upstage/<api>_<sample>.json`. These become the fixtures for all later tests.
3. Before committing fixtures: check the dataset license, make sure no personal data from a real person is included, and confirm no API key appears in any saved file or script.
4. Record the answers below. Each answer needs a fixture path or a docs link as evidence.

---

## 1. Document Classify

- [ ] Endpoint and request format (file upload vs. URL, content type)
- [ ] How the four labels (`invoice`, `receipt`, `passport`, `bank_statement`) are declared
- [ ] Response: label field, **confidence field** (name, range 0–1 or other)
- [ ] Behavior for an unrelated image (what comes back instead of a label)

**Finding:**
**Evidence:**
**Design impact:** F2 threshold routing (`τ_cls`), `classification_policy.py`

## 2. Information Extract

- [ ] Request format: how the schema is declared (field names, types, nested arrays for `transactions[]`)
- [ ] Allowed values of `location_granularity`; exact location format at word level (page, bounding box shape, units)
- [ ] Locations for **nested array cells** (each transaction's date, description, debit, credit, balance), or only for the row, or none
- [ ] Per-field **confidence**: returned for document-level fields? for nested cells?
- [ ] Behavior when a field is absent from the image (null, empty, omitted)

**Finding:**
**Evidence:**
**Design impact:** F3 `ExtractionResult`, F4 rules 1–3, F5 highlight granularity

## 3. Document OCR

- [ ] Word-level text, confidence, bounding box format
- [ ] **Coordinate system compared with Information Extract locations** (same origin, same units, same page size?)
- [ ] Reading order and how words are grouped (lines/blocks)

**Finding:**
**Evidence:**
**Design impact:** F4 grounding check (matching OCR words inside an IE box), F5 overlay rendering

## 4. Billing and usage

- [ ] Do responses report **billed pages** (field name)?
- [ ] Does any usage/billing **query API** exist (console docs, API reference)?
- [ ] In automatic Standard/Enhanced mode, is the **applied tier** reported?
- [ ] Current per-page rates for the endpoint/plan actually used; update `config/pricing.yaml` (`version`, `as_of`)

**Finding:**
**Evidence:**
**Design impact:** F8 `CostProvider`, `api_calls` columns, cost range display

## 5. Solar

- [ ] Model name to use and whether it is still available (the model lineup changes)
- [ ] Endpoint and request format (OpenAI-compatible chat or other)
- [ ] `usage` token counts in the response (field names)
- [ ] Current token rates; update `config/pricing.yaml` and `SOLAR_MODEL`

**Finding:**
**Evidence:**
**Design impact:** F9 narrative client, F8 token cost

## 6. Dataset (`nn-auto-bench-ds`)

- [ ] Where and how to download it; license terms for committing samples
- [ ] Count per category; are ground-truth labels available?
- [ ] Bank statements: which fields are printed (owner, account number, balance, deposit amount, bank name, transaction table)?
- [ ] Are transaction tables present, and in which order (oldest first or newest first)?
- [ ] Image quality range (resolution, skew, handwriting) that the thresholds must handle

**Finding:**
**Evidence:**
**Design impact:** required fields, `deposit_amount` meaning, reconciliation order handling, evals ground truth

---

## Decisions to record

| Decision | Options | Decision | Rationale |
|---|---|---|---|
| `deposit_amount` meaning | total deposits in the statement period / a single deposit / drop the field | | |
| `bank_name` in the account key | exclude (default) / include | | |
| Required fields (force review if missing) | `owner_name`, `account_number`, `balance` (default) + others | | |
| Initial thresholds | `τ_cls`, `τ_ie`, `τ_ocr` (defaults 0.90 / 0.90 / 0.85) | | |

## Fallbacks if something is not available

| If this is missing | Then |
|---|---|
| Locations for nested transaction cells | Highlight at **row level**; keep word-level highlights for document-level fields; update F5 and the review UI scope |
| Per-field IE confidence for nested cells | Gate transaction cells on OCR word confidence + grounding + balance reconciliation only |
| IE and OCR coordinates differ | Normalize both to a page-relative scale in one adapter module before matching |
| Classify confidence is not returned | Revisit F2: there is no threshold to route on; consider a different routing signal before building F2 |
| Billed pages in responses | Use the input page count |
| Applied tier in auto mode | Store a min–max cost range and label it *estimated* |
| Usage/billing query API | Keep the proxy; add `UpstageBillingProvider` later if one appears |
| Solar `usage` tokens | Approximate by text length and mark the cost *estimated* |

## Exit checklist

- [ ] All six sections answered with evidence
- [ ] Fixtures saved and reviewed for secrets and personal data
- [ ] Decisions table filled
- [ ] `config/pricing.yaml` and `.env.example` updated
- [ ] `design.md` updated; section 8 replaced by a link to this file; no **[VERIFY]** left
- [ ] PR merged into `dev`
