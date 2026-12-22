# Doc Intelligence — Design Spec

Frontend design for **upstage-doc-intelligence**: batch document upload → classification → information extraction (IE) → validation → human review.
UI language: **English**. Visual direction: modern fintech (Toss-like) — light grey canvas, white rounded cards, one strong blue accent, big bold headings, generous spacing.

Source of truth for exact values: `screens/*.dc.html`. Visual reference: `previews/`. Where this spec and the sources disagree, **this spec wins** (see “Known gaps”).

---

## 1. Processing pipeline (business rules)

```
Upload ──► Classify ──► Information Extraction ──► Validation ──► (Review if needed) ──► Export
                │
                └── class ≠ "Bank statement" → stops after Classify (status: "Classified · no IE")
```

| Rule | Detail |
|---|---|
| Stage order | `Upload → Classify → Information Extraction → Validation` |
| IE gate | **Only documents classified as `Bank statement` go to IE.** All other classes end after Classify. |
| Classes | `Bank statement`, `Invoice`, `Receipt`, `Contract` (+ `Uncertain`, `Failed`) |
| Class review | If top class confidence is low (e.g. Bank statement 58% vs Invoice 31%) → status `Uncertain`, user must **Set class** before it can continue. |
| Field review | IE field confidence below the **review threshold (default 85%, configurable)** → document goes to review queue. |
| Validation examples | Balances must reconcile across transactions; statement period dates valid; required fields present. |
| Failure | Unreadable / blank page → `Failed`, action **Re-upload**. |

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
| Highlight box (doc viewer) | outline `#90C2FF`, fill `rgba(49,130,246,0.08)`; low-confidence: outline `#FFB020`, fill `rgba(255,176,32,0.14)` | same | Bounding boxes on the original document |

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
- Document-type chips: `Auto-detect` (default, selected) · Invoice · Receipt · Contract · Bank statement.
- Dropzone (dashed `#90C2FF`, radius 24): icon, “Drop files here, or browse”, accepted types `PDF, JPG, PNG, TIFF, DOCX · up to 20 MB each`. Real `<input type="file" multiple>`.
- File list card: “N files ready”, “Clear all”; each row: extension badge, name (ellipsis), size · pages, status badge (`Ready` or `Check quality` for low-res scans), remove button.
- Bottom bar: total count & size, estimated time, primary CTA **Start extraction**.

### 2. Extraction in progress
- Eyebrow “Batch #ID · N files”; headline states both stages, e.g. “All 24 files classified. Extracting 3 of 8 bank statements…”; note that the user can leave the page.
- **4-step stepper**: Upload ✓ · Classify ✓ · Information Extraction (active, caption “Bank statements only”) · Validation (waiting). Done = filled accent circle with check; active = soft accent with accent border; pending = grey.
- Two progress bars: **Classify** (n/N, green when done) and **Information Extraction** (n/#bank statements) with caption explaining only bank statements go to IE.
- Class chips: `Bank statement 8 → IE` (accent), Invoice 7, Receipt 5, Contract 2 (neutral), Uncertain 1 (warning), Failed 1 (error).
- Live activity list: status dot · file name · class · status text (`Extracting fields`, `Queued for IE`, `Extracted · 7.1s`, `Classified · no IE`, `Class needs review`, `Unreadable`).
- Actions: “See results so far” (soft accent), “Cancel batch”.
- Should update live (polling or SSE/WebSocket).

### 3. Batch summary
- Header: “Batch #ID · Completed”, “N documents processed”, one-line totals (classified count · bank statements extracted · total time · per-document time). Actions: **Export CSV / JSON**, **Review N documents** (primary; N = class reviews + IE reviews).
- **Segmented tabs**: `Classification · 24` | `Information Extraction · 8`.
- **Classification tab**
  - Stat cards: Classified · Needs review (low class confidence) · Failed · Classify time (+ per document).
  - “Document classes” bar list: class, bar, count, note (`→ Information Extraction` for Bank statement, `Classify only` for others, `Needs review` for Uncertain). Avg. class confidence on the right.
  - “Needs your attention”: Uncertain docs (with top-2 class scores, action **Set class**) and Failed docs (action **Re-upload**).
- **Information Extraction tab**
  - Stat cards: Extracted (of N bank statements) · Needs review (# low-confidence fields) · Field confidence avg (x of y fields ≥ threshold) · IE time (+ per document).
  - “Confidence by field” bar list (Account holder, Bank name, Statement period, Opening balance, Closing balance, Transactions…), bar color = success / warning vs threshold.
  - “Needs your attention”: bank statements with low-confidence fields or failed validation, action **Review**.

### 4. Review & edit
Only bank statements reach this screen for field review (class reviews use a simpler “Set class” flow).
- Top bar: back to summary, file name, meta (Bank statement · page x of y · n fields need review), document pager (“1 of 2”, prev / next).
- **Left: original document viewer** — zoom control, “Show all boxes” toggle, page render with bounding-box highlights per extracted field (bank name, account holder, account no., period, currency, transactions table, closing balance); low-confidence boxes in warning color. Selecting a field on the right scrolls/highlights its box (and vice-versa). The page stays white in dark mode.
- **Right: Extracted fields panel** — filter chips `All 8` / `Needs review 2`; fields: Account holder, Bank name, Account number (masked), Statement period, Currency, Opening balance, Closing balance — each with label, confidence %, editable input. Low-confidence fields get warning tint + hint (e.g. “Opening + credits − debits = 15,218,000 ✓ — confirm the printed value”, “End date is partly cut off — confirm the last day”).
- **Transactions** row: row count, validation result (“running balance matches”), confidence, **Edit table** → opens an editable grid (date, description, debit, credit, balance) with per-row balance check.
- Footer: **Save draft**, **Approve & next** (primary).

### 5. History
- Title + summary (“1,284 documents across 62 batches in the last 30 days”).
- Search (file name, vendor, batch), status filter pills (All / Extracted / Needs review / Failed), date range.
- Table: Document (name + batch), Type, Status badge, Fields (extracted / total), Processed (relative date), Duration. Pagination. Row click → document detail / review.
- Add a **Class** vs **IE** distinction: non-bank-statement rows show status `Classified` and Fields `—`.

### 6. Document types
- List of types (left): `Bank statement` (IE · 11 fields, selected) · `Invoice` / `Receipt` / `Contract` (“Classify only”).
- Config card: **Information Extraction · On** + **review threshold** slider (50–99%, default 85%).
- Field table for Bank statement: `account_holder`, `bank_name`, `account_number` (mask all but last 3), `statement_start`, `statement_end` (after start), `currency` (ISO 4217), `opening_balance`, `closing_balance` (= opening + Σ credit − Σ debit), `transactions` (Table; running balance matches every row), `total_debit`, `total_credit` (optional). “+ Add field”, “+ New document type”.

---

## 4. Known gaps (fix while implementing)

1. The **Edit table** (transactions grid) view is not designed yet — build it as a modal or full-width panel using the `DataTable` style from History, with inline-editable cells and a per-row balance check.
2. **History** sample rows predate the classify/IE split — apply the rule in §3.5.
3. **Upload** document-type chips: with automatic Classify, keep `Auto-detect` as default; a manual pick should act as a class hint/override.
4. **Review queue** nav item has no dedicated screen yet — reuse the Summary “Needs your attention” list across all batches.
5. Sample data (file names, numbers) is illustrative only.

---

## 5. Implementation notes
- Suggested stack: React + TypeScript, Tailwind (map tokens in §2 to `theme.extend.colors`) or CSS variables with `[data-theme="dark"]`.
- Components to build: `AppShell`, `Sidebar`, `ThemeSwitch`, `Logo`, `Button` (primary / soft / ghost), `Chip`, `StatusBadge`, `StatCard`, `Stepper`, `ProgressBar`, `SegmentedTabs`, `BarList`, `FileRow`, `Dropzone`, `DataTable`, `FieldInput` (with confidence + hint), `DocumentViewer` (page image + bbox overlay).
- Accessibility: real `<button>`/`<a>`/`<input>`; tabs with `role="tab"` + `aria-selected`; progress bars with `role="progressbar"`; icon-only buttons need `aria-label`; text contrast ≥ 4.5:1 in both themes.
