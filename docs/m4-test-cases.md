# M4 test cases: extraction review

Covers the extraction part of F5 ([design.md](design.md#f5--human-in-the-loop-review)). Sections 1–3 are automated tests in the repository, section 4 was run by a script in a real browser, and section 5 needs a person. Nothing here calls the Upstage API except H2.

```bash
cd backend
pytest tests/test_extraction_review.py tests/test_blob_store.py tests/test_upload_dedupe.py tests/test_balance_rows.py
```

## Latest run

| | |
|---|---|
| Automated tests run at | 2027-01-02 01:36:05 – 01:37:04 (UTC+09:00) |
| Browser checks run at | 2027-01-02 01:34:24 – 01:35:48 (UTC+09:00) |
| Code | branch `feat/m4-extraction-review`, `5b7b051` plus `opening_balance` and the check on balance rows outside the table |
| Cases (sections 1–3) | **Pass 27 / 27 (100.0%) · Fail 0 / 27 (0.0%)** |
| Browser checks (section 4) | **Pass 26 / 26 (100.0%) · Fail 0 / 26 (0.0%)** |
| Manual checks (section 5) | **Pass 2 / 2 (100.0%)** (H3 moved to M5) |
| All backend tests | 384 of 384 passed; `ruff check`, frontend type check and build pass |

A case passes only if every automated test behind it passes.

This run covers the changes made after the first version (`d2a13e4`): no time limit on reviews, days waited, confidences in the transaction table, and computed values in mismatch reasons.

An earlier run the same day (12:57:22) had one failure, in the M3 test X10. It was a real bug in the application and is fixed: see [B1](#b1-first-uploads-could-fail-on-windows).

## 1. Task detail and check (`test_extraction_review.py`)

**Pass 10 / 10 (100.0%)**

| ID | Case | Expected | Result |
|---|---|---|---|
| D1 | Open a pending task | unmasked values, both confidences, word boxes and reasons per value | Pass |
| D2 | Date copied from the row above | returned empty and marked `date_carried`, because it is not printed | Pass |
| D3 | Personal data in responses | task detail is `no-store`; the task list has no extracted values | Pass |
| D4 | Statement waiting for 30 days, past `BLOB_TTL_HOURS` | values and image still available; uploading the file again is a duplicate of it; it can be confirmed | Pass |
| D9 | Raw extraction file missing | no values; confirming gives 409 | Pass |
| D10 | Running balance, statement balance and deposit total that do not add up | the reason gives the computed value and the difference | Pass |
| D5 | Check uncorrected values | every problem reported; only `invalid_format` is blocking; nothing saved | Pass |
| D6 | Check corrected values | no problems | Pass |
| D7 | Rows removed before the check | problem paths count the submitted rows | Pass |
| D8 | Day and month order unclear | reported and blocked; accepted once the reviewer picks the order | Pass |

## 2. Confirm (`test_extraction_review.py`)

**Pass 9 / 9 (100.0%)**

| ID | Case | Expected | Result |
|---|---|---|---|
| F1 | Confirm corrected values | `CONFIRMED`; stored display values replaced; full values kept in the temporary blob store for M5 | Pass |
| F2 | `human_edited` | set on changed values only; the gate's flags stay | Pass |
| F3 | Rows | a corrected date reaches the rows that take it; removed and added rows are recorded; the reviewer's row type is kept | Pass |
| F4 | Invalid format (six kinds) | 422 with the paths; nothing saved | Pass |
| F5 | Other rules still fail | confirmed, with the remaining problems in the response | Pass |
| F6 | Malformed body: unknown row, row used twice, missing field, bad row type, extra key | 422; nothing saved | Pass |
| F7 | Task closed, missing or of the other type | 409, 404, 409 | Pass |
| F8 | Four confirmations at once | one saved, three get 409; no mix of values. Confirming one document leaves the others | Pass |
| F9 | Personal data and cost | corrected name and account number absent from the database and logs; no Upstage call | Pass |

## 3. Discard, blob store, failed documents and balance rows (`test_extraction_review.py`, `test_blob_store.py`, `test_upload_dedupe.py`, `test_balance_rows.py`)

**Pass 8 / 8 (100.0%)**

| ID | Case | Expected | Result |
|---|---|---|---|
| X1 | Discard a `content_full` duplicate (set by the test) | `DISCARDED_DUPLICATE`, task `discarded` | Pass |
| X2 | Discard anything else | 409 | Pass |
| X3 | Blob key outside the store | refused | Pass |
| X4 | First files written at the same moment | all stored ([B1](#b1-first-uploads-could-fail-on-windows)) | Pass |
| X5 | Upload the file of a `FAILED` document again, at once and two days later | not a duplicate; Classify is called again | Pass |
| X6 | Opening or closing row that IE built from a summary | dropped together with its boxes and confidences; balance rows printed in the table stay; responses recorded before `opening_balance` keep all rows | Pass |
| X7 | `opening_balance` in the running-balance check | the first transaction is checked, oldest or newest first; an opening row in the table takes priority; the statement balance is checked even if no row has a balance | Pass |
| X8 | `opening_balance` empty or unreadable | empty is fine; unreadable is `invalid_format` | Pass |

## 4. Browser checks on real samples

**Pass 26 / 26 (100.0%)**

Chrome, driven by a script, against a **copy** of the local database: the five statements uploaded for R3 in [m3-test-cases.md](m3-test-cases.md#5-manual-check-with-the-real-api-paid-about-005-per-statement), with their recorded API responses. The API key was empty. The five had already been approved by the time of this run, so they were set back to pending in the copy. The script is not in the repository, because it needs those local samples.

| ID | Case | Actual | Result |
|---|---|---|---|
| U1 | Open all five statements | image shown; every value flagged as read uncertainly has its box. Values marked: `d8fd426d` 6, `e48345c0` 2, `eb2c4fab` 18, `f0bf7427` 22, `d1243862` 9 | Pass |
| U2 | Select row 26 of 28 | image zooms to 164% and scrolls to the word; the cell stays selected | Pass |
| U3 | Click a box in the image | its input gets the focus, even if the filter was hiding it | Pass |
| U4 | Filter "Needs review" | `d8fd426d`: 2 of 6 fields, 2 of 7 rows | Pass |
| U5 | Type an invalid amount | Approve is disabled, `Ctrl+Enter` does nothing; Restore brings the model value back | Pass |
| U6 | Refresh with unsaved edits | edits kept; "Undo all changes" removes them | Pass |
| U7 | Remove, restore, insert a row | row count and running balance follow | Pass |
| U8 | `f0bf7427`: 11 dates such as `03/05/2018` | one click on "Day first" clears all 11 errors | Pass |
| U9 | Correct `d8fd426d` and approve | 5 values edited, `CONFIRMED`, account number masked in the database, next statement opens. The account number is redacted in the image, so a made-up one was typed | Pass |
| U10 | Open a decided task | its state is shown, without values | Pass |
| U11 | Keyboard only | edit and approve with Tab and `Ctrl+Enter` | Pass |
| U12 | Discard | button only on a document marked `content_full` (set by hand in the copy); the task closes | Pass |
| U13 | Someone else decides first | error message, page stays open | Pass |
| U14 | Past the 24-hour lifetime; then with the raw file missing | image and form shown as usual; a message instead of the form | Pass |
| U15 | Dark theme; 800 px window | no horizontal overflow | Pass |
| U16 | Approve the last one | back to an empty queue | Pass |
| U17 | Script errors on any page | none | Pass |
| U18 | Days waited, for tasks 1, 25 and 73 hours old | “Less than a day”, “1 day”, “3 days” in the queue, and on the review page; the queue table fits at 1280 and 1440 px | Pass |
| U19 | Confidence under each transaction value, in all five statements | 362 cells match the API; 16 low values marked; none under empty cells | Pass |
| U20 | `d1243862`: balances that do not add up | the computed value and the difference are shown for all 8 rows. The statement balance equals the closing row and is not marked. The statement itself prints these numbers; nothing was misread | Pass |
| U21 | `178d2c77`: page 1 of 4, balances printed once a day | the statement balance is not marked; the closing row is (expected 680.46, printed 1,164.53). Row 16 (no description) and row 19 (two transactions merged) are marked | Pass |
| U22 | Reasons of a marked cell | open in a box next to the cell, which follows scrolling, does not cover the footer, and closes with Esc or a click elsewhere; Restore works with mouse and keyboard; light, dark and 800 px | Pass |
| U23 | Colors in `178d2c77` | violet only on the closing balance; rows 16, 18, 19 and 22 teal (“Row may be misread”); text contrast at least 4.5 in both themes | Pass |
| U24 | Edited values, and rule 9 (`178d2c77` gated again in the copy) | edited cells and fields are gray with “Edited · Restore”; a value that is still wrong keeps its color; Restore brings back value, color and confidences. Rule 9 marks rows 4, 17, 19 and 23 | Pass |
| U25 | Mouse in the image | the wheel zooms at the pointer (50–600%), also with a value selected; dragging moves the page and does not select a box; a click still does | Pass |
| U26 | Opening balance, typed into `f0bf7427`, which prints none | 2,317.59 (correct): no mark; 2,300.00: the oldest row is marked; text that is not an amount blocks approval. Edits saved before the field existed still load | Pass |

The first runs led to these changes: the date order choice (U8; before, all 11 dates had to be retyped), `Ctrl+Enter` (before, 84 Tab presses to the button), a fix for overflow in a narrow window, and a wider table. A screenshot from U18 showed that long batch ids pushed the Waiting column and the Review button out of view; the ids now wrap, and U18 checks the width.

## 5. Manual checks

**Pass 2 / 2 (100.0%)** (H3 moved to M5). These need a person's judgment or spend API credit.

| ID | Steps | Expected | Result |
|---|---|---|---|
| H1 | Review the five statements in the queue against their images | the boxes, colors and reasons lead you to the real errors; nothing needed is missing | **Pass**: all five approved, 2027-01-01 15:53 – 23:36 (UTC+09:00) |
| H2 | Upload a new statement with the real API (about $0.05), then review it | it reaches the queue and can be approved | **Pass**: `178d2c77` was extracted with the real API (2027-01-01 23:48) and approved (2027-01-02 01:46, UTC+09:00). It was approved without corrections, so the misread rows 16–19 and 22–23 are in the confirmed values |
| H3 | Discard a real content duplicate | moved to **M5**: content duplicates are not detected before that | Moved to M5 |

The manual review led to these changes:

- Mismatch reasons show the computed value and the difference (D10, U20).
- The violet highlight is brighter in the dark theme, and rows that may be misread have their own color (U23).
- Reasons open next to the cell instead of above the table (U22).
- Edited values are gray, with “Edited · Restore” (U24).
- The statement balance is compared with the right row ([B2](#b2-statement-balance-compared-with-the-wrong-row)).
- The wheel zooms the image, and dragging moves it (U25).
- Balance rows are no longer built from a summary (X6, X7, U26).

To repeat H1: start the backend and the frontend, open `http://localhost:5173/review?type=extraction`, and choose Review. There is no time limit.

## B1: first uploads could fail on Windows

`test_two_uploads_share_the_limit` (X10 in M3) failed once: one document ended `FAILED` with `internal_error`.

- **Cause.** `BlobStore` checked that a file stays in its folder with `Path.resolve()`, which reads the disk. On Windows the answer can change form while another thread is creating the folder, and a valid file was refused. It affects documents that are extracted together while the folder does not exist yet.
- **Reproduced.** 150 rounds of four simultaneous first writes gave 15 to 21 errors in each of three runs.
- **Fix.** The paths are compared as text, without reading the disk. The same test then passed in all repeats (X4).

## B2: statement balance compared with the wrong row

Found in manual review of `178d2c77`: Balance and the closing row both read £1,164.53, yet Balance was marked with “last transaction has 682.12”.

- **Cause.** The check ignored the closing row and used the last transaction *with a printed balance*. A later debit of 1.66 without a balance was left out. For the same reason, rows were only compared when two neighbors both had a balance, so most of this statement was never checked.
- **Fix.** Amounts of rows without a balance are carried on to the next printed balance. The statement balance must equal the closing row or the balance after the last transaction (rule 6 in [design.md F4](design.md#f4--confidence-gate-and-validation)).
- **Effect.** Old and new rules were compared on all stored extractions. `178d2c77` has 7 balances checked instead of 1, and only its closing row is marked, because the end balance belongs to page 4. In the other statements no value is newly marked.
- **Rows read one line off.** Rule 8 finds only the ends of a shift (a row without a description, a row without an amount). Rule 9 (row alignment) compares the printed positions and also finds row 17 in between. On all stored extractions it marks rows 4, 17, 19 and 23 of this statement, all real errors, and nothing in the others. It runs at extraction, so documents extracted earlier do not have its flags.

## Known limits

- **Raw personal data is kept until the review.** Nothing is deleted by age; see Retention in [design.md F6](design.md#f6--pii-masking-and-account-key).
- **Missing or masked account number.** A statement can be confirmed without a usable account number. M5 stores it without an account; see [design.md F7](design.md#f7--persistence-and-idempotency).
