# M4 test cases: extraction review

Covers the extraction part of F5 ([design.md](design.md#f5--human-in-the-loop-review)). Sections 1–3 are automated tests in the repository, section 4 was run by a script in a real browser, and section 5 needs a person. Nothing here calls the Upstage API except H2.

```bash
cd backend
pytest tests/test_extraction_review.py tests/test_blob_store.py
```

## Latest run

| | |
|---|---|
| Automated tests run at | 2027-01-01 13:00:38 – 13:01:24 (UTC+09:00) |
| Browser checks run at | 2027-01-01 13:01:31 – 13:02:25 (UTC+09:00) |
| Code | branch `feat/m4-extraction-review`, uncommitted changes on top of `cd50609` |
| Cases (sections 1–3) | **Pass 21 / 21 (100.0%) · Fail 0 / 21 (0.0%)** |
| Browser checks (section 4) | **Pass 17 / 17 (100.0%) · Fail 0 / 17 (0.0%)** |
| Manual checks (section 5) | **Not run: 0 of 3** |
| All backend tests | 363 of 363 passed; `ruff check`, frontend type check and build pass |

A case passes only if every automated test behind it passes.

An earlier run the same day (12:57:22) had one failure, in the M3 test X10. It was a real bug in the application and is fixed: see [B1](#b1-first-uploads-could-fail-on-windows).

## 1. Task detail and check (`test_extraction_review.py`)

**Pass 8 / 8 (100.0%)**

| ID | Case | Expected | Result |
|---|---|---|---|
| D1 | Open a pending task | unmasked values, both confidences, word boxes and reasons per value | Pass |
| D2 | Date copied from the row above | returned empty and marked `date_carried`, because it is not printed | Pass |
| D3 | Personal data in responses | task detail is `no-store`; the task list has no extracted values | Pass |
| D4 | Values past their lifetime (`BLOB_TTL_HOURS`) | not returned; confirming gives 409 | Pass |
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

## 3. Discard and blob store (`test_extraction_review.py`, `test_blob_store.py`)

**Pass 4 / 4 (100.0%)**

| ID | Case | Expected | Result |
|---|---|---|---|
| X1 | Discard a `content_full` duplicate (set by the test) | `DISCARDED_DUPLICATE`, task `discarded` | Pass |
| X2 | Discard anything else | 409 | Pass |
| X3 | Blob key outside the store | refused | Pass |
| X4 | First files written at the same moment | all stored ([B1](#b1-first-uploads-could-fail-on-windows)) | Pass |

## 4. Browser checks on real samples

**Pass 17 / 17 (100.0%)**

Chrome, driven by a script, against a **copy** of the local database: the five statements uploaded for R3 in [m3-test-cases.md](m3-test-cases.md#5-manual-check-with-the-real-api-paid-about-005-per-statement), with their recorded API responses. The API key was empty. The script is not in the repository, because it needs those local samples.

| ID | Case | Actual | Result |
|---|---|---|---|
| U1 | Open all five statements | image shown; every value flagged as read uncertainly has its box. Values marked: `d8fd426d` 6, `e48345c0` 2, `eb2c4fab` 18, `f0bf7427` 22, `d1243862` 9 | Pass |
| U2 | Select row 26 of 28 | image zooms to 164% and scrolls to the word; the details stay visible | Pass |
| U3 | Click a box in the image | its input gets the focus, even if the filter was hiding it | Pass |
| U4 | Filter "Needs review" | `d8fd426d`: 2 of 5 fields, 2 of 7 rows | Pass |
| U5 | Type an invalid amount | Approve is disabled, `Ctrl+Enter` does nothing; Restore brings the model value back | Pass |
| U6 | Refresh with unsaved edits | edits kept; "Undo all changes" removes them | Pass |
| U7 | Remove, restore, insert a row | row count and running balance follow | Pass |
| U8 | `f0bf7427`: 11 dates such as `03/05/2018` | one click on "Day first" clears all 11 errors | Pass |
| U9 | Correct `d8fd426d` and approve | 5 values edited, `CONFIRMED`, account number masked in the database, next statement opens. The account number is redacted in the image, so a made-up one was typed | Pass |
| U10 | Open a decided task | its state is shown, without values | Pass |
| U11 | Keyboard only | edit and approve with Tab and `Ctrl+Enter` | Pass |
| U12 | Discard | button only on a document marked `content_full` (set by hand in the copy); the task closes | Pass |
| U13 | Someone else decides first | error message, page stays open | Pass |
| U14 | Expired values | message instead of the form | Pass |
| U15 | Dark theme; 800 px window | no horizontal overflow | Pass |
| U16 | Approve the last one | back to an empty queue | Pass |
| U17 | Script errors on any page | none | Pass |

The first runs led to these changes: the date order choice (U8; before, all 11 dates had to be retyped), `Ctrl+Enter` (before, 84 Tab presses to the button), a fix for overflow in a narrow window, and a wider table.

## 5. Manual checks

**Not run.** These need a person's judgment or spend API credit.

| ID | Steps | Expected | Result |
|---|---|---|---|
| H1 | Review the five statements in the queue against their images | the boxes, colors and reasons lead you to the real errors; nothing needed is missing | Not run |
| H2 | Upload a new statement with the real API (about $0.05), then review it | it reaches the queue and can be approved | Not run |
| H3 | Discard a real content duplicate | moved to **M5**: content duplicates are not detected before that | Moved to M5 |

To run H1: start the backend and the frontend, open `http://localhost:5173/review?type=extraction`, and choose Review. The five statements expire on 2027-01-02 at 12:29 (UTC+09:00), 24 hours after upload.

## B1: first uploads could fail on Windows

`test_two_uploads_share_the_limit` (X10 in M3) failed once: one document ended `FAILED` with `internal_error`.

- **Cause.** `BlobStore` checked that a file stays in its folder with `Path.resolve()`, which reads the disk. On Windows the answer can change form while another thread is creating the folder, and a valid file was refused. It affects documents that are extracted together while the folder does not exist yet.
- **Reproduced.** 150 rounds of four simultaneous first writes gave 15 to 21 errors in each of three runs.
- **Fix.** The paths are compared as text, without reading the disk. The same test then passed in all repeats (X4).

## Known limits

- **Expired tasks stay in the queue.** After `BLOB_TTL_HOURS` (24) a pending task can no longer be confirmed, and uploading the file again is refused as a duplicate. To be handled with the TTL cleanup in M5.
- **Missing or masked account number.** A statement can be confirmed without a usable account number. M5 must decide where its transactions go, because it has no account key.
