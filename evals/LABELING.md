# Ground-truth labeling guide

Rules for writing and checking ground-truth files. The scorer (`backend/src/docflow/evals/`) assumes these rules, so a file that breaks them scores the model against a labeling habit instead of the document.

## Where files live

| What | Path | In git |
|---|---|---|
| Ground truth, one file per image | `data/ground_truth/<image stem>.json` | no: names, account numbers, and upstream dataset licenses are unverified |
| Eval runs (raw API responses, predictions, reports) | `data/eval_runs/<run_id>/` | no |
| This guide, the scorer, the scripts | `evals/`, `backend/src/docflow/evals/`, `scripts/` | yes |

## Workflow

1. Draft from the dataset labels: `python scripts/draft_ground_truth.py --metadata <metadata.jsonl>` (from the repo root, with the backend venv). The script never overwrites an existing file without `--force`.
2. Open each draft next to its image. Fix values, add the transactions (the dataset has no table labels), write anything unusual in `meta.notes`, and set `meta.verified` to `true`.
3. Run the APIs: `python scripts/run_eval.py --run-id <name>` (paid).
4. Score: `python scripts/score_eval.py --pred data/eval_runs/<name>/pred`. Use `--verified-only` once enough files are verified.

## File format

```json
{
  "image": "<file name>",
  "category": "invoice | receipt | passport | bank_statement | others",
  "fields": {"owner_name": "", "account_number": "", "bank_name": null, "balance": "", "deposit_amount": null},
  "transactions": [{"row_type": "opening | transaction | closing", "date": "", "description": "",
                    "debit": null, "credit": null, "balance": ""}],
  "meta": {"order": "oldest_first | newest_first", "source": "", "verified": false,
           "quality_flags": [], "expected_review": false, "notes": "", "dataset_fields": {}}
}
```

Only `bank_statement` files have `fields` and `transactions`; for every other category, only the category is scored. `meta.dataset_fields` keeps the original dataset labels for reference and is never scored.

## Value rules

| Kind | Write | Example |
|---|---|---|
| Not printed | `null` (never `""`) | `"bank_name": null` |
| Amount | plain decimal string: no currency, no separators, keep printed decimals | `€ 3,240,000,000.00` → `"3240000000.00"`; `502.941.139` → `"502941139"` |
| Date | ISO `YYYY-MM-DD`; `--MM-DD` when no year is printed | `11 Jan 13` → `"2013-01-11"`; `1 Sept.` → `"--09-01"` |
| Text | as printed, whitespace collapsed; join continuation lines with one space | `"Payment to NatWest Mage Pay Ref: 001587905"` |
| Values | as **printed**, even when the document is wrong: do not correct arithmetic | HSBC sample, 2 Oct: printed `60.000.000` → `"60000000"` |

The scorer normalizes amounts, dates, case and spacing, so these rules decide meaning, not formatting.

## Field rules (bank statements)

- **`owner_name`**: the account holder's name without honorifics (`Mr.`, `Mrs.`, `Dr.`, …). Fix obvious OCR slips in dataset labels against the image (`lakovos` → `Iakovos`).
- **`account_number`**: the account number as printed, not the IBAN or sort code.
- **`bank_name`**: the issuing bank as printed in the header or logo text; `null` if only a BIC/SWIFT code is printed.
- **`balance`**: the printed closing or end balance of the statement.
- **`deposit_amount`**: the printed total of deposits for the period (`Payments In`, `Paid in`), even if it disagrees with the column sum; `null` if not printed. The pipeline does the same, and its validator sends the field to review when the printed total differs from the sum of credits (decision of 2026-12-18 in `docs/api-notes.md`).

## Transaction rules

- One entry per printed row of the transaction table, in **printed order**; record the order in `meta.order`.
- **Keep** the balance rows of the table and mark them with `row_type` (decision of 2026-12-19): they let the running-balance check cover the first and last movements.
  - `"opening"`: `Balance B/F`, `Brought forward`, `Start balance`, `Opening Balance` rows inside the table.
  - `"closing"`: `Closing Balance`, `End balance`, `Carried forward` rows inside the table.
  - `"transaction"`: every row that moves money, whatever its wording.
  - A separate summary box outside the table (such as the HSBC "Summary for Account Balance") is **not** a row; its totals go to the statement fields only.
  - Balance rows have `debit` and `credit` `null`, and their date as printed (`null` if none; the carry-down rule below does not apply to them).
- `description`: the Description column, including its continuation lines (such as `Ref: …`); exclude the separate Details/Type column (`Credit`, `On-line Banking`).
- `debit` / `credit`: by **column**, not by the wording. Money out, Withdrawals, Paid out, and Transfer are `debit`; Money in, Deposits, and Paid In are `credit`. The other one is `null`.
- A row that prints no date **takes the date of the nearest row above it** that has one: statements print a date once for several same-day rows. In the HSBC sample (`2a28148b`), the two rows under `21 Sept.` are `"--09-21"`. Use `null` only when no transaction row above has a date.

## Data quality: flag, never drop

Real documents are messy, and the gate exists to catch that, so a document stays in the set whenever its true values can be read. Describe what is wrong with it instead:

- **`meta.quality_flags`**: every tag that applies, from this list (add a new tag here before using it).

  | Tag | Meaning |
  |---|---|
  | `balance_mismatch` | the printed running balance or closing balance does not add up |
  | `summary_mismatch` | a printed summary (totals box) disagrees with the transaction table |
  | `low_resolution` | characters or separators are hard to read at native resolution |
  | `mixed_separators` | thousands or decimal separators other than `1,234.56`, or mixed in one document |
  | `yearless_dates` | dates are printed without a year |
  | `carried_dates` | some rows print no date and take the date above |
  | `handwriting` | handwritten values or marks overlap the content |
  | `stamps` | stamps or seals overlap the content |

- **`meta.expected_review`** (bank statements only): `true` if a correct gate must send the document to a person **even when every value is read correctly**, because the printed document is inconsistent (a `balance_mismatch`, or a printed deposit total that differs from the sum of credits). Otherwise `false`.

Exclude a document only when its true values cannot be determined: illegible, cut off, or not the labeled document type. Do not delete the file. Set `meta.excluded` to the reason; the report must state how many were excluded and why. (The scorer does not read `meta.excluded` yet: move such files out of the ground-truth folder until it does.)

## How the scorer judges

- Documents: classification is exact on `category`. Extraction is scored for ground-truth bank statements, end to end: a statement classified as something else scores every field as missing.
- Fields: amounts compare as decimals; dates compare as ISO dates, and month-day only when the truth has no year; names ignore honorifics; account numbers ignore spaces and punctuation; text ignores case, spacing, and spaces around punctuation. A value for a `null` field is wrong. The report also gives a string similarity (1 − normalized edit distance).
- Transactions: rows are paired in order (a reversed read is also tried); a pair needs at least 3 of 5 matching cells. The report gives row precision, recall and F1, and cell accuracy over paired rows.
- Gate: if a prediction lists `needs_review` paths, the report counts *false passes* (wrong and not flagged), *caught errors*, and *unneeded reviews*.
- Document routing: a prediction with any `needs_review` path counts as sent to review, and is compared with `meta.expected_review` (caught, missed, needless review).
- On documents with `expected_review: true`, a correctly read value can still be flagged by a validator (for example `balance` on the HSBC sample). The field-level gate counts it as an *unneeded review*; read it together with document routing, where that review is needed.
- Data quality: the report shows accuracy for `all`, `clean` (no flags), and each flag. Flagged documents always stay in `all`.
