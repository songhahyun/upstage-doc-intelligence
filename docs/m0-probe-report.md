# M0 probe report

Real API responses for the nine probe images used in milestone M0. Findings and decisions that follow from them are in [api-notes.md](api-notes.md); the survey of all 32 bank statements is in [bank-statement-survey.md](bank-statement-survey.md).

| | |
|---|---|
| Runs | 2026-12-18 15:31–15:33 +09:00 (dataset samples: Classify, IE, OCR) · 2026-12-21 13:12–13:13 +09:00 (unrelated images: Classify) |
| Models | `document-classify-261113`, `information-extract-261113`, `ocr-260930` |
| Scripts | `scripts/probe_classify.py`, `scripts/probe_extract.py`, `scripts/probe_ocr.py` |
| Raw responses | `data/fixtures/upstage/` (local, gitignored) |
| Images | originals in `data/probe_images/dataset/` and `data/probe_images/others/` (local, gitignored); copies below are resized to 1200 px on the long side |

Classify used five classes: `invoice`, `receipt`, `passport`, `bank_statement`, `others` (descriptions in `scripts/probe_classify.py`).

## Summary

| Image | Expected | Classify | `confidence_score` | `prompt_tokens` | Other calls |
|---|---|---|---|---|---|
| [dataset `004f2823`](#dataset-004f2823-invoice) | invoice | `invoice` | 0.98 | 930 | — |
| [dataset `01f581a9`](#dataset-01f581a9-receipt) | receipt | `receipt` | 0.99 | 752 | — |
| [dataset `313f902c`](#dataset-313f902c-passport) | passport | `passport` | 0.99 | 857 | — |
| [dataset `00898408`](#dataset-00898408-bank-statement) | bank_statement | `bank_statement` | 0.98 | 1,852 | IE, OCR |
| [dataset `2a28148b`](#dataset-2a28148b-bank-statement) | bank_statement | `bank_statement` | 0.98 | 1,584 | IE, OCR |
| [cat photo](#cat-photo) | others | **HTTP 400** (no text) | — | — | — |
| [chalkboard menu](#chalkboard-menu) | others | `others` | 0.95 | 814 | — |
| [business card](#business-card) | others | `others` | 0.95 | 616 | — |
| [electricity bill](#electricity-bill) | others or invoice | `invoice` | 0.94 | 3,070 | — |

Every response also carried `"confidence": "high"`.

What this shows:

- All five dataset samples were labeled correctly at 0.98–0.99.
- Documents of other types go to `others` at 0.95, **above `τ_cls = 0.90`**, so `others` is routed to review regardless of confidence (design F2).
- An image with **no text is rejected with HTTP 400**, not labeled. Decision: classification review with reason `no_text`.
- A utility bill is labeled `invoice`. In this pipeline that ends in `DONE_UNSUPPORTED`, so it costs nothing extra.

## Dataset samples (`nn-auto-bench-ds`)

### Dataset `004f2823` (invoice)

![Typed invoice with stamps and handwriting](assets/m0-probe/dataset-004f2823-invoice.jpg)

Classify: `invoice`, 0.98. A 1994 typed invoice with received stamps and handwritten notes.

### Dataset `01f581a9` (receipt)

![Thermal restaurant receipt](assets/m0-probe/dataset-01f581a9-receipt.jpg)

Classify: `receipt`, 0.99. A thermal receipt from a restaurant, slightly faded at the bottom.

### Dataset `313f902c` (passport)

![Passport data page on a cloth background](assets/m0-probe/dataset-313f902c-passport.jpg)

Classify: `passport`, 0.99. A passport data page with a machine-readable zone, photographed on cloth.

### Dataset `00898408` (bank statement)

![Bank statement with a transaction table](assets/m0-probe/dataset-00898408-bank-statement.jpg)

| Call | Result |
|---|---|
| Classify | `bank_statement`, 0.98 |
| OCR | 247 words, page confidence 0.998, `numBilledPages` 1, page 800×1035 px |
| IE (`location_granularity=all`, `confidence=true`, amounts as `number`) | 5 fields and 15 rows × 5 cells; every confidence `high`; `bank_name` empty (no bank name is printed as such, only the BIC `HSBCGB2LXXX`); `prompt_tokens` 6,080, `completion_tokens` 2,568 |

### Dataset `2a28148b` (bank statement)

![HSBC statement with a summary box and transactions](assets/m0-probe/dataset-2a28148b-bank-statement.jpg)

| Call | Result |
|---|---|
| Classify | `bank_statement`, 0.98 |
| OCR | 204 words, page confidence 0.988, `numBilledPages` 1, page 829×952 px |
| IE (same request) | 5 fields and 11 rows × 5 cells; one `low`: `deposit_amount`; `prompt_tokens` 5,480, `completion_tokens` 1,861 |

Errors found in this IE response (details in [api-notes.md §2](api-notes.md#2-information-extract)):

- `deposit_amount` 608,201,000 (`low`) while its word box points at the printed `€90,000,000`. Grounding catches it.
- A `Paid In` amount read as a debit (`high`), because the description says "Withdrawal … Cash Debit". Only the running-balance check catches it.
- Summary rows (Start balance, End balance) returned as transactions. These are now kept with `row_type`.

The printed statement is itself inconsistent: the 19 Nov balance breaks the running balance, and the summary box disagrees with the table.

## Unrelated images (Wikimedia Commons)

### Cat photo

![Tabby cat sitting on a wall](assets/m0-probe/others-cat.jpg)

Classify: **HTTP 400** `invalid_request_error`, `[Input Error] No text elements were detected in the input file.`

### Chalkboard menu

![Handwritten restaurant menu on a chalkboard](assets/m0-probe/others-menu.jpg)

Classify: `others`, 0.95. Handwritten with prices, but not read as a receipt.

### Business card

![Hair salon business card](assets/m0-probe/others-business-card.jpg)

Classify: `others`, 0.95.

### Electricity bill

![Greek electricity bill](assets/m0-probe/others-electricity-bill.jpg)

Classify: `invoice`, 0.94. The closest of the five classes; the account details were already blanked by the uploader.

## Image sources and licenses

| File | Source | License |
|---|---|---|
| `dataset-*.jpg` | [nanonets/nn-auto-bench-ds](https://huggingface.co/datasets/nanonets/nn-auto-bench-ds) | dataset card says MIT; the upstream sources it aggregates do not state their terms ([api-notes.md §6](api-notes.md#6-dataset-nn-auto-bench-ds)) |
| `others-cat.jpg` | [Cat November 2010-1a.jpg](https://commons.wikimedia.org/wiki/File:Cat_November_2010-1a.jpg) by Alvesgaspar | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) (resized) |
| `others-menu.jpg` | [Menu du jour d'un restaurant asiatique lyonnais en 2017.jpg](https://commons.wikimedia.org/wiki/File:Menu_du_jour_d%27un_restaurant_asiatique_lyonnais_en_2017.jpg) | CC0 |
| `others-business-card.jpg` | [Business card of German hair salon "Adrenalin – the art of hairdesign"](https://commons.wikimedia.org/wiki/File:Business_card_of_German_hair_salon_%22Adrenalin_-_the_art_of_hairdesign%22_from_2010_with_chemical_formula_of_adrenaline_as_graphical_element.jpg) | CC0 |
| `others-electricity-bill.jpg` | [20151210E electricity bill 2015.jpg](https://commons.wikimedia.org/wiki/File:20151210E_electricity_bill_2015.jpg) by Rakoon | CC0 |
