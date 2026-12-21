# Bank statement survey (`nn-auto-bench-ds`)

Checked by eye on 2026-12-21 for M0 ([api-notes.md §6](api-notes.md#6-dataset-nn-auto-bench-ds)). Source: the Hugging Face folder `imagesets/0992c072-65ca-4fa3-8a3d-d1066b7bcff0` (44 images), matched against `metadata.jsonl`. Images are kept locally in `data/dataset/bank_statements/` (gitignored), not in the repository.

## What is in the folder

| | Count |
|---|---|
| Images in the folder | 44 |
| Statement rows in `metadata.jsonl` (`image_path`) | 32 |
| Images used only as another row's context example (`ctx_1_image_path`) | 12 (includes `00898408`, which earlier notes treated as a sample) |
| Unique files among the 32 (byte-identical: `a7f749a2` = `bdb93cbc`) | 31 |
| Unique documents among the 31 (the same RBS statement rendered three ways: `159ec635`, `405ece0a`, `eb2c4fab`) | 29 |

`3bcaaa87` (a sample) is also byte-identical to `bc619d1f` (a context image).

The counts below are over the **29 unique documents**.

## Printed fields

| Field | Printed | Not printed | Notes |
|---|---|---|---|
| `owner_name` | 18 | 11 | missing: 3 screenshots and 1 statement without a name, 2 redacted (blurred), 3 placeholders (`Business name`, `CUSTOMER NAME`, `[Company Name]`), 2 later pages |
| `account_number` | 19 | 8 | plus **2 masked** (`•••••••1234`, `XXXXXXXX1284`); missing: 2 screenshots and 1 statement without one, 2 redacted, 1 placeholder (`0000000000`), 1 template, 1 later page |
| `balance` (closing / end) | 17 | 12 | includes 1 template placeholder (`9999`) among the 12; some print it only as a table row (`Ending Balance`, `End balance`) |
| deposit total (`deposit_amount`) | 14 | 15 | labels vary: `Paid In`, `Total deposits`, `Deposits & credits`, `Total money in`, `Payments in`, `Total credits` |
| bank name | 25 | 4 | usually a logo or letterhead, not a labeled field |
| transaction table | 28 | 1 | the blank template has no rows |

All three required fields are printed in full together in 13 of 29.

## Transaction order

| Order | Count |
|---|---|
| Oldest first | 22 |
| Newest first | 5 (`2a8a551d`, `3bcaaa87`, `8fb40fb7`, `addfe647`, `f0bf7427`) |
| Not sorted | 1 (`086e870e`: 17/10, 16/10, 16/10, 17/10) |
| No rows | 1 |

`adf3488a` is oldest first with one row out of place (`08/12` between `17/12` and `19/12`).

## Table layouts that affect parsing

- Separate debit and credit columns: most documents; the column order varies (credit before debit in the RBS statements, `2a28148b`, `adf3488a`, `d1243862`).
- One signed amount column: `3bcaaa87`, `a29edb40`, `cae5214d` (`-25.00`), `0d657672` (debits printed negative in a debit column).
- Direction as a suffix: `Cr` / `Dr` (`8fb40fb7`, `addfe647`), `Cr.` on the balance (`f0bf7427`), trailing minus `14.43-` (`49cb3047`).
- **Direction shown only by color** (red/green): `d8fd426d`. Text alone cannot tell debit from credit.
- Sections instead of one table (Deposits, Card withdrawals), no balance column: `49cb3047`.
- Balance printed only on the last row of a date group: `178d2c77`, `37822e5d`, `e48345c0`.
- Opening/closing rows inside the table: most documents (`Opening balance`, `BRIGHT FORWARD`, `Balance B/FWD`, `Beginning Balance`, `Ending Balance`).
- Columns cut off at the edge: `086e870e` (credit), `2a8a551d` (balance, under a dropdown), `a0d1eabd`, `f0bf7427` (narration).

## Image quality range

| Kind | Count | Examples |
|---|---|---|
| Clean digital render | 13 | RBC, CIBC, Monzo, Nationwide, RBS |
| Synthetic paper texture (crumpled) | 3 | `a29edb40`, `cae5214d`, `cc2c5ade` |
| Phone photo of paper | 2 | `0d657672` (skew, punch marks, **handwritten note**), `4d6ae34d` (curved page, finger in frame) |
| Web or app screenshot | 7 | `086e870e`, `2a8a551d`, `8fb40fb7`, `a0d1eabd`, `addfe647`, `d8fd426d`, `f0bf7427` |
| Template or placeholder | 3 | `d1243862`, `f2a2cab4` (blank), `f30dee73` |
| Other | 1 | `c1b71f22` (tutorial callouts drawn over the page) |

- Size: 453×640 to 2066×2336 px. Below 600 px wide: `086e870e` (562), `8018dbe1` (453, text barely legible), `d8fd426d` (468×221).
- Redacted (blurred) owner and account number: `a0d1eabd`, `d8fd426d`.
- Later pages without the header: `adf3488a` (page 2 of 5), `c1b71f22` (page 2 of 2). Many others are page 1 of N, so the printed closing balance may not match the last row.
- Printed data is internally inconsistent in several templates (RBS running balance, TD debit/credit columns, HSBC summary box), as already noted for `2a28148b`.

## Design impact

- **Required fields:** no field beyond `owner_name`, `account_number`, `balance` is printed often enough to require: deposit total 14/29, bank name 25/29 (optional, not in the account key). About half the documents will reach review for a missing required field, which is the intended behavior.
- **Masked account numbers** (2 of 29) must not become account keys: two masked numbers with the same last digits would share a key. The F4 format check should reject a masked number (`•`, `*`, `X` runs) as missing.
- **Newest-first order** (5) and **unsorted rows** (1): the running-balance check must keep trying both orders (F4 rule 6), and an unsorted statement will fail it and reach review.
- **Direction by color only** (`d8fd426d`): debit and credit cannot be told apart from text; expect review.
- **Content duplicates** for F1/F7: the three RBS renderings are a ready test case for content-level dedupe (same transactions, different files).
- **Evals:** report the placeholder, redacted and blank documents as their own slice, or exclude them with a count (decision "Messy documents in evals").
