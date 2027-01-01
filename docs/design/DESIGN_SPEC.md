# Doc Intelligence — Design Spec

Frontend design for **upstage-doc-intelligence**: batch image upload → classification → OCR + information extraction (IE) → validation → human review.
UI language: **English**. Visual direction: modern fintech (Toss-like) — light grey canvas, white rounded cards, one strong blue accent, big bold headings, generous spacing.

Source of truth for exact values: `screens/*.dc.html`. Visual reference: `previews/`. Where this spec and the sources disagree, **this spec wins** (see “Known gaps”).

**Behavior and data come from [design.md](../design.md) and [api-notes.md](../api-notes.md).** This spec covers look and layout only; if it disagrees with them on classes, fields, review rules or limits, they win. The screen sources and previews predate this alignment and still show the old sample fields and classes.

---

## 1. Processing pipeline (business rules)

```
Upload ──► Classify ──► Information Extraction ──► Validation ──► (Review if needed) ──► Store
                │
                └── class ≠ "Bank statement" → stops after Classify (status: "Classified · no IE")
```

| Rule | Detail |
|---|---|
| Stage order | `Upload → Classify → Information Extraction → Validation` |
| IE gate | **Only documents classified as `Bank statement` go to OCR + IE.** All other classes end after Classify. |
| Classes | `Bank statement`, `Invoice`, `Receipt`, `Passport`, plus `None of these` (`others`). `Uncertain` and `Failed` are statuses, not classes. |
| Class review | Class confidence below `τ_cls` (0.90), a model answer of `others`, or an image with no text → status `Uncertain`, user must **Set class** before it can continue. Classify returns one class and one score, so there is no runner-up to show. |
| Field review | A field or transaction cell goes to review if any F4 rule fires: IE confidence `low`; OCR word confidence below `τ_ocr` (0.90); value differs from the OCR text; invalid format; required field missing; balance mismatch. One such item sends the document to the review queue. |
| Confidence display | IE confidence is `high` / `low` only, never a percentage. Percentages are for class confidence and OCR confidence. |
| Validation examples | Running balance reconciles across transactions; last row matches the statement balance; dates and amounts readable; required fields (`owner_name`, `account_number`, `balance`) present. |
| Failure | API or processing error after retries → `Failed`, action **Retry**. An image with no text is not a failure: it goes to class review. |

### Document / field statuses

| Status | Meaning | Light fg / bg | Dark fg / bg |
|---|---|---|---|
| Extracted / Done | Success | `#0A8A55` / `#E5F8EF` | `#3DD68C` / `#12352A` |
| Needs review / Uncertain | Human check needed | `#9A5B00` / `#FFF4E0` | `#FFC15A` / `#3A2C12` |
| Failed | Could not process | `#D22030` / `#FFEBEE` | `#FF6B76` / `#3D1A1F` |
| In progress | Running | `#1B64DA` / `#E8F3FF` | `#6AA8FF` / `#1A2A47` |
| Classified · no IE / Reviewed | Neutral, finished | `#4E5968` / `#F2F4F6` | `#A9AEB9` / `#2C2C35` |

Bar / dot colors (not text): success `#03B26C`, warning `#FFB020`, error `#F04452`, neutral `#B0B8C1` (dark `#5A5F6B`).

---

## 2. Design tokens

### Color

| Token | Light | Dark | Use |
|---|---|---|---|
| `bg.canvas` | `#F2F4F6` | `#17171C` | Page background, inset areas, row dividers |
| `bg.surface` | `#FFFFFF` | `#202027` | Cards, sidebar, inputs |
| `bg.subtle` | `#E5E8EB` | `#2C2C35` | Progress track, segmented-control track, doc viewer bg |
| `border.default` | `#E5E8EB` | `#2C2C35` | Sidebar border, input border |
| `border.strong` | `#D1D6DB` | `#3A3A44` | Chip outline |
| `text.primary` | `#191F28` | `#ECEDF1` | Headings, values |
| `text.secondary` | `#4E5968` | `#A9AEB9` | Body, labels |
| `text.tertiary` | `#6B7684` | `#9096A3` | Meta (file size, timestamps) |
| `accent` | `#1B64DA` | `#1B64DA` | Primary button bg, logo tile, active step |
| `accent.text` | `#1B64DA` | `#6AA8FF` | Links, active nav text |
| `accent.soft` | `#E8F3FF` | `#1A2A47` | Active nav bg, secondary button bg |
| `on.accent` | `#FFFFFF` | `#FFFFFF` | Text on primary button |
| Highlight box (doc viewer) | outline `#90C2FF`, fill `rgba(49,130,246,0.08)`; needs review, by kind of reason: reading unsure `#FFB020`, invalid or missing `#F04452`, does not add up (balances and totals only) `#8B5CF6`, row may be misread (rule 8: no description, debit and credit in one row, no amount, misplaced; rule 9: values from different lines) `#0D9488`, each with a 14–16% fill | same on the page image, which stays white; on the dark panel (cells, fields, legend) “does not add up” is `#A78BFA` with a 28% fill and “row may be misread” `#2DD4BF` with 24%, because they are hard to see there otherwise | Bounding boxes on the original document |

The original document page in the Review viewer stays **white with dark text in both themes** (it represents paper).

### Typography
- Font: **Inter** (400/500/600/700/800), fallback `system-ui, sans-serif`.
- Page title (h1): 30–34px / 800 / letter-spacing −0.03em
- Section title (h2): 17px / 700
- Stat number: 32px / 800
- Body: 15–16px / 500–600
- Label / meta: 13–14px / 600; small meta 12–13px

### Shape & spacing
- Radius: cards 20–24px · buttons 12–16px · chips/pills 20px (fully rounded) · status badges 8px · inputs 10px · logo tile 9px
- Spacing: page padding 48–56px · card padding 20–24px · section gap 24px · grid gap 12–16px
- Touch targets ≥ 44px. Primary CTA height 48–56px.
- Shadows: none, except the document page in the viewer.

### Layout
- App shell: left **sidebar 200–240px** (logo, nav, theme switch pinned at bottom) + fluid main content with `max-width` 720–1060px centered.
- Sidebar nav: `Upload`, `Review queue`, `History`, `Document types`. Active item = `accent.soft` bg + `accent.text`, 700 weight.
- Responsive: sidebar wraps above content on narrow screens; tables scroll horizontally in their card.

### Logo
Blue tile (`#1B64DA`, 30×30, radius 9) with a white stroke icon: **magnifying glass + check mark**, followed by wordmark “Doc Intelligence” (16px / 800).
SVG (24×24, stroke `#FFFFFF`, width 2.4, round caps/joins):
```html
<circle cx="10" cy="10" r="6.5"/><path d="M15 15l5.5 5.5"/><path d="M6.8 9.6l2.6 2.6 7.8-7.8"/>
```

### Theme switch
Bottom-left of the sidebar (floating bottom-left on Review, which has no sidebar). Label + icon (moon “Dark mode” in light theme, sun “Light mode” in dark theme) + small switch (34×20 track, 16px knob). Implement as a real theme toggle (CSS variables / `data-theme`), persisted in `localStorage`, defaulting to `prefers-color-scheme`.

---

## 3. Screens

| # | Screen | Route (suggested) | Preview |
|---|---|---|---|
| 1 | Batch upload | `/upload` | `previews/*/1-batch-upload.png` |
| 2 | Extraction in progress | `/batches/:id/progress` | `2-extraction-progress.png` |
| 3 | Batch summary | `/batches/:id` | `3-batch-summary.png` |
| 4 | Review & edit | `/documents/:id/review` | `4-review-edit.png` |
| 5 | History | `/history` | `5-history.png` |
| 6 | Document types | `/document-types` | `6-document-types.png` |

Flow: Upload → (Start extraction) → Progress → (auto / “See results so far”) → Summary → (“Review N documents”) → Review → (Approve & next) → next document … → back to Summary.

### 1. Batch upload
- Title “Upload documents” + helper text (up to 50 files).
- Document-type chips: `Auto-detect` (default, selected) · Invoice · Receipt · Passport · Bank statement.
- Dropzone (dashed `#90C2FF`, radius 24): icon, “Drop files here, or browse”, accepted types `PNG, JPG, JPEG · up to 10 MB each`. Real `<input type="file" multiple>`.
- File list card: “N files ready”, “Clear all”; each row: extension badge, name (ellipsis), size, status badge (`Ready` or `Check quality` for low-res scans), remove button.
- Bottom bar: total count & size, estimated time, primary CTA **Start extraction**.

### 2. Extraction in progress
- Eyebrow “Batch #ID · N files”; headline states both stages, e.g. “All 24 files classified. Extracting 3 of 8 bank statements…”; note that the user can leave the page.
- **4-step stepper**: Upload ✓ · Classify ✓ · Information Extraction (active, caption “Bank statements only”) · Validation (waiting). Done = filled accent circle with check; active = soft accent with accent border; pending = grey.
- Two progress bars: **Classify** (n/N, green when done) and **Information Extraction** (n/#bank statements) with caption explaining only bank statements go to IE.
- Class chips: `Bank statement 8 → IE` (accent), Invoice 7, Receipt 5, Passport 2 (neutral), Uncertain 1 (warning), Failed 1 (error).
- Live activity list: status dot · file name · class · status text (`Extracting fields`, `Queued for IE`, `Extracted · 7.1s`, `Classified · no IE`, `Class needs review`, `Failed`).
- Actions: “See results so far” (soft accent), “Cancel batch”.
- Should update live (polling or SSE/WebSocket).

### 3. Batch summary
- Header: “Batch #ID · Completed”, “N documents processed”, one-line totals (classified count · bank statements extracted · total time · per-document time). Actions: **Export CSV / JSON**, **Review N documents** (primary; N = class reviews + IE reviews).
- **Segmented tabs**: `Classification · 24` | `Information Extraction · 8`.
- **Classification tab**
  - Stat cards: Classified · Needs review (low class confidence) · Failed · Classify time (+ per document).
  - “Document classes” bar list: class, bar, count, note (`→ Information Extraction` for Bank statement, `Classify only` for others, `Needs review` for Uncertain). Avg. class confidence on the right.
  - “Needs your attention”: Uncertain docs (with the model's class, its confidence and the review reason, action **Set class**) and Failed docs (action **Retry**).
- **Information Extraction tab**
  - Stat cards: Extracted (of N bank statements) · Needs review (# flagged fields) · Fields passed (x of y fields with no review reason) · OCR + IE time (+ per document).
  - “Pass rate by field” bar list (Account holder, Account number, Balance, Total deposits, Bank name, Transactions): share of statements where the field needed no review.
  - “Needs your attention”: bank statements with fields that need review, action **Review**.

### 4. Review & edit
Only bank statements reach this screen for field review (class reviews use a simpler “Set class” flow).
- Top bar: back to summary, file name, meta (Bank statement · n fields need review), document pager (“1 of 2”, prev / next).
- **Left: original document viewer** — zoom control, wheel to zoom at the pointer, drag to move, “Show all boxes” toggle, page render with bounding-box highlights per extracted field (account holder, account number, balance, total deposits, bank name, and each transaction cell), drawn from the IE word boxes; boxes that need review are colored by kind of reason, with a legend. A value that is not printed has no box. Selecting a field on the right scrolls/highlights its box (and vice-versa). The page stays white in dark mode.
- **Right: Extracted fields panel** — filter chips `All 6` / `Needs review 2`; fields: Account holder, Account number, Opening balance, Balance, Total deposits, Bank name — each with label, IE confidence (`high` / `low`), OCR confidence %, editable input. Fields that need review get warning tint + the reason (e.g. “Value differs from the OCR text”, “Total deposits differ from the sum of credits”).
- **Transactions** row: row count, validation result (“running balance matches”), then the editable table (row type, date, description, debit, credit, balance) in the same panel, so the image stays visible. Cells are marked one by one; each value has its two confidences under it in small type (`High · 99.2%`, low ones in the warning color); selecting a marked or edited cell opens a small box right next to it with the reasons and the model value, so they stay in view in a long table. An edited value is gray (`rgba(107,118,132,0.16)`, dark `rgba(255,255,255,0.11)`) with “Edited · Restore” in place of the confidences, unless a check still fails on it. Rows can be removed, restored and inserted.
- Footer: **Discard** (only when every transaction already exists), **Undo all changes**, **Approve & next** (primary, `Ctrl+Enter`; blocked while a value fails format validation).

### 5. History
- Title + summary (“1,284 documents across 62 batches in the last 30 days”).
- Search (file name, batch), status filter pills (All / Extracted / Needs review / Failed), date range.
- Table: Document (name + batch), Type, Status badge, Fields (extracted / total), Processed (relative date), Duration. Pagination. Row click → document detail / review.
- Add a **Class** vs **IE** distinction: non-bank-statement rows show status `Classified` and Fields `—`.

### 6. Document types
- List of types (left): `Bank statement` (IE · 5 fields + transactions, selected) · `Invoice` / `Receipt` / `Passport` (“Classify only”).
- Config card (read-only; values come from the server configuration): **Information Extraction · On**, class threshold `τ_cls` 0.90, OCR threshold `τ_ocr` 0.90. IE has no threshold.
- Field table for Bank statement (names and rules from design.md F3; no fields can be added in the UI):

  | Field | Label | Type | Required | Rule |
  |---|---|---|---|---|
  | `owner_name` | Account holder | text | yes | stored masked |
  | `account_number` | Account number | text | yes | stored masked, last 4 characters visible; a number printed masked counts as missing |
  | `opening_balance` | Opening balance | amount | no | printed in a summary; the running balance starts from it when the table has no opening row |
  | `balance` | Balance | amount | yes | matches the last transaction row |
  | `deposit_amount` | Total deposits | amount | no | printed total for the period; matches Σ credit |
  | `bank_name` | Bank name | text | no | |
  | `transactions` | Transactions | table | no | `row_type`, `date`, `description`, `debit`, `credit`, `balance`; running balance matches every row |

---

## 4. Known gaps (fix while implementing)

1. The previews show an **Edit table** button; the table is edited in place instead (§3.4).
2. **History** sample rows predate the classify/IE split — apply the rule in §3.5.
3. **Upload** document-type chips: with automatic Classify, keep `Auto-detect` as default; a manual pick should act as a class hint/override.
4. **Review queue** nav item reuses the Summary “Needs your attention” list across all batches, with a **Waiting** column: whole days since the document entered review (“3 days”) and the date. The review pages show the same number of days.
5. Sample data (file names, numbers) is illustrative only.
6. **Screen sources and previews** still show the old classes and fields (Contract, statement period, currency, 85% threshold). Use the lists in this spec.
7. **Cancel batch**, **Export CSV / JSON** and the **History** search have no API in design.md §5.1. Leave them out until they are added there.

---

## 5. Implementation notes
- Suggested stack: React + TypeScript, Tailwind (map tokens in §2 to `theme.extend.colors`) or CSS variables with `[data-theme="dark"]`.
- Components to build: `AppShell`, `Sidebar`, `ThemeSwitch`, `Logo`, `Button` (primary / soft / ghost), `Chip`, `StatusBadge`, `StatCard`, `Stepper`, `ProgressBar`, `SegmentedTabs`, `BarList`, `FileRow`, `Dropzone`, `DataTable`, `FieldInput` (with confidence + hint), `DocumentViewer` (page image + bbox overlay).
- Accessibility: real `<button>`/`<a>`/`<input>`; tabs with `role="tab"` + `aria-selected`; progress bars with `role="progressbar"`; icon-only buttons need `aria-label`; text contrast ≥ 4.5:1 in both themes.
