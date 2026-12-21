# M0 probe report

Real API responses for the nine probe images used in milestone M0. Findings and decisions that follow from them are in [api-notes.md](api-notes.md); the survey of all 32 bank statements is in [bank-statement-survey.md](bank-statement-survey.md).

| | |
|---|---|
| Runs | 2026-12-18 15:31–15:33 +09:00 (dataset samples: Classify, IE, OCR) · 2026-12-21 13:12–13:13 +09:00 (unrelated images: Classify) |
| Models | `document-classify-261113`, `information-extract-261113`, `ocr-260930` |
| Scripts | `scripts/probe_classify.py`, `scripts/probe_extract.py`, `scripts/probe_ocr.py` |
| Raw responses | `data/fixtures/upstage/` (local, gitignored) |
| Images | originals in `data/probe_images/dataset/` and `data/probe_images/others/` (local, gitignored); the copies here are 1200 px on the long side: click a thumbnail to open it |

Classify used five classes: `invoice`, `receipt`, `passport`, `bank_statement`, `others` (descriptions in `scripts/probe_classify.py`). Every successful response also carried `"confidence": "high"`.

## Dataset samples (`nn-auto-bench-ds`)

| Image | Sample | Expected | Classify | `confidence_score` | `prompt_tokens` | OCR and IE |
|---|---|---|---|---|---|---|
| <a href="assets/m0-probe/dataset-004f2823-invoice.jpg"><img src="assets/m0-probe/dataset-004f2823-invoice.jpg" width="140" alt="Typed invoice"></a> | `004f2823` | invoice | `invoice` | 0.98 | 930 | — |
| <a href="assets/m0-probe/dataset-01f581a9-receipt.jpg"><img src="assets/m0-probe/dataset-01f581a9-receipt.jpg" width="140" alt="Restaurant receipt"></a> | `01f581a9` | receipt | `receipt` | 0.99 | 752 | — |
| <a href="assets/m0-probe/dataset-313f902c-passport.jpg"><img src="assets/m0-probe/dataset-313f902c-passport.jpg" width="140" alt="Passport data page"></a> | `313f902c` | passport | `passport` | 0.99 | 857 | — |
| <a href="assets/m0-probe/dataset-00898408-bank-statement.jpg"><img src="assets/m0-probe/dataset-00898408-bank-statement.jpg" width="140" alt="Bank statement"></a> | `00898408` | bank_statement | `bank_statement` | 0.98 | 1,852 | OCR: 247 words, confidence 0.998, 1 billed page. IE: 5 fields + 15 rows × 5 cells, all `high`; `bank_name` empty (only the BIC is printed) |
| <a href="assets/m0-probe/dataset-2a28148b-bank-statement.jpg"><img src="assets/m0-probe/dataset-2a28148b-bank-statement.jpg" width="140" alt="HSBC bank statement"></a> | `2a28148b` | bank_statement | `bank_statement` | 0.98 | 1,584 | OCR: 204 words, confidence 0.988, 1 billed page. IE: 5 fields + 11 rows × 5 cells; one `low` (`deposit_amount`, wrong) |

- All five were labeled correctly at 0.98–0.99.
- IE was called with `location_granularity=all`, `confidence=true` and amounts as `number` (tokens: 6,080 / 2,568 and 5,480 / 1,861 prompt / completion).
- Errors in the `2a28148b` IE response ([api-notes.md §2](api-notes.md#2-information-extract)):
  - `deposit_amount` 608,201,000 (`low`), while its word box points at the printed `€90,000,000`. Grounding catches it.
  - A `Paid In` amount read as a debit (`high`), because the description says "Withdrawal … Cash Debit". Only the running-balance check catches it.
  - Summary rows (Start balance, End balance) came back as transactions. They are now kept with `row_type`.
- The `2a28148b` statement is itself inconsistent as printed: the 19 Nov balance breaks the running balance, and the summary box disagrees with the table.

## Unrelated images (Wikimedia Commons)

| Image | Sample | Expected | Classify | `confidence_score` | `prompt_tokens` |
|---|---|---|---|---|---|
| <a href="assets/m0-probe/others-cat.jpg"><img src="assets/m0-probe/others-cat.jpg" width="140" alt="Cat photo"></a> | cat photo | others | **HTTP 400** `invalid_request_error`: `[Input Error] No text elements were detected in the input file.` | — | — |
| <a href="assets/m0-probe/others-menu.jpg"><img src="assets/m0-probe/others-menu.jpg" width="140" alt="Chalkboard menu"></a> | handwritten menu on a chalkboard | others | `others` | 0.95 | 814 |
| <a href="assets/m0-probe/others-business-card.jpg"><img src="assets/m0-probe/others-business-card.jpg" width="140" alt="Business card"></a> | business card | others | `others` | 0.95 | 616 |
| <a href="assets/m0-probe/others-electricity-bill.jpg"><img src="assets/m0-probe/others-electricity-bill.jpg" width="140" alt="Electricity bill"></a> | Greek electricity bill (account details blanked by the uploader) | others or invoice | `invoice` | 0.94 | 3,070 |

- An image with **no text is rejected with HTTP 400**, not labeled. Decision: classification review with reason `no_text`.
- Documents of other types go to `others` at 0.95, **above `τ_cls = 0.90`**, so `others` is routed to review regardless of confidence (design F2).
- A utility bill is labeled `invoice`. In this pipeline that ends in `DONE_UNSUPPORTED`, so it costs nothing extra.
- The menu has prices and handwriting but was not read as a receipt.

## Image sources and licenses

| File | Source | License |
|---|---|---|
| `dataset-*.jpg` | [nanonets/nn-auto-bench-ds](https://huggingface.co/datasets/nanonets/nn-auto-bench-ds) | dataset card says MIT; the upstream sources it aggregates do not state their terms ([api-notes.md §6](api-notes.md#6-dataset-nn-auto-bench-ds)) |
| `others-cat.jpg` | [Cat November 2010-1a.jpg](https://commons.wikimedia.org/wiki/File:Cat_November_2010-1a.jpg) by Alvesgaspar | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) (resized) |
| `others-menu.jpg` | [Menu du jour d'un restaurant asiatique lyonnais en 2017.jpg](https://commons.wikimedia.org/wiki/File:Menu_du_jour_d%27un_restaurant_asiatique_lyonnais_en_2017.jpg) | CC0 |
| `others-business-card.jpg` | [Business card of German hair salon "Adrenalin – the art of hairdesign"](https://commons.wikimedia.org/wiki/File:Business_card_of_German_hair_salon_%22Adrenalin_-_the_art_of_hairdesign%22_from_2010_with_chemical_formula_of_adrenaline_as_graphical_element.jpg) | CC0 |
| `others-electricity-bill.jpg` | [20151210E electricity bill 2015.jpg](https://commons.wikimedia.org/wiki/File:20151210E_electricity_bill_2015.jpg) by Rakoon | CC0 |
