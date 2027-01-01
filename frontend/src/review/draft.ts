// State of an extraction review (F5): the reviewer's edits on top of the extracted values.
import type {
  ExtractedValue,
  Extraction,
  ExtractionCheck,
  RowField,
  StatementField,
  StatementValues,
  ValueFlag,
} from "../api/types";

export const ROW_FIELDS: RowField[] = ["row_type", "date", "description", "debit", "credit", "balance"];

export interface DraftRow {
  key: string;
  source_row: number | null; // null: added by the reviewer
  removed: boolean;
  cells: Record<RowField, string>;
}

export interface Draft {
  fields: Record<StatementField, string>;
  rows: DraftRow[];
  dayfirst: boolean | null; // the reviewer's answer when the order of dates is unclear
}

/** One value on the page: a statement field ("balance") or a cell ("r3.credit"). */
export type ValueId = string;

export const cellId = (row: DraftRow, name: RowField): ValueId => `${row.key}.${name}`;

export function initialDraft(extraction: Extraction): Draft {
  return {
    fields: Object.fromEntries(extraction.fields.map((f) => [f.name, f.value])) as Draft["fields"],
    rows: extraction.rows.map((r) => ({
      key: `r${r.index}`,
      source_row: r.index,
      removed: false,
      cells: Object.fromEntries(r.cells.map((c) => [c.name, c.value])) as DraftRow["cells"],
    })),
    dayfirst: null,
  };
}

export function emptyRow(): DraftRow {
  return {
    key: `n${crypto.getRandomValues(new Uint32Array(1))[0]}`,
    source_row: null,
    removed: false,
    cells: { row_type: "transaction", date: "", description: "", debit: "", credit: "", balance: "" },
  };
}

export function toValues(draft: Draft): StatementValues {
  return {
    fields: draft.fields,
    rows: draft.rows.filter((r) => !r.removed).map((r) => ({ source_row: r.source_row, ...r.cells })),
    dayfirst: draft.dayfirst,
  };
}

/** The extracted values by id. */
export function indexEvidence(extraction: Extraction): Map<ValueId, ExtractedValue> {
  const out = new Map<ValueId, ExtractedValue>(extraction.fields.map((f) => [f.name, f]));
  for (const row of extraction.rows) for (const c of row.cells) out.set(`r${row.index}.${c.name}`, c);
  return out;
}

/** Problems found by the last check, by id. Paths count the rows that were submitted. */
export function indexIssues(check: ExtractionCheck, checked: Draft): Map<ValueId, ExtractionCheck["issues"]> {
  const rows = checked.rows.filter((r) => !r.removed);
  const out = new Map<ValueId, ExtractionCheck["issues"]>();
  for (const issue of check.issues) {
    const cell = /^transactions\[(\d+)\]\.(\w+)$/.exec(issue.path);
    const row = cell && rows[Number(cell[1])];
    const id = row ? `${row.key}.${cell[2]}` : issue.path;
    out.set(id, [...(out.get(id) ?? []), issue]);
  }
  return out;
}

// Reasons about how the value was read. They no longer apply once a person typed the value;
// the others are about the value itself and come from the latest check.
const READING_REASONS = new Set([
  "ie_low_confidence",
  "ocr_low_confidence",
  "grounding_mismatch",
  "not_grounded",
  "row_misaligned",
]);

export function openReasons(
  evidence: ExtractedValue | undefined,
  edited: boolean,
  issues: Map<ValueId, ValueFlag[]> | null, // null: not checked yet
  id: ValueId,
): ValueFlag[] {
  const flags = evidence?.flags ?? [];
  const reading = edited ? [] : flags.filter((f) => READING_REASONS.has(f.code));
  const values = issues ? (issues.get(id) ?? []) : flags.filter((f) => !READING_REASONS.has(f.code));
  return [...reading, ...values];
}

/** The date an empty date cell stands for: the one above, as the server fills it in. */
export function carriedDate(rows: DraftRow[], index: number): string {
  const { cells } = rows[index];
  if (cells.row_type !== "transaction" || !(cells.debit || cells.credit || cells.balance)) return "";
  for (let i = index - 1; i >= 0; i--) {
    const above = rows[i];
    if (!above.removed && above.cells.row_type === "transaction" && above.cells.date) return above.cells.date;
  }
  return "";
}

// Unsaved edits survive a refresh. They hold personal data, so they are kept for this tab
// only (sessionStorage) and removed when the task is decided.
const storageKey = (taskId: string) => `docflow.review.${taskId}`;

/** `original` fills in fields that did not exist yet when the draft was saved. */
export function loadDraft(taskId: string, original: Draft): Draft | null {
  try {
    const saved = sessionStorage.getItem(storageKey(taskId));
    if (!saved) return null;
    const draft = JSON.parse(saved) as Draft;
    return { ...draft, fields: { ...original.fields, ...draft.fields } };
  } catch {
    return null;
  }
}

export function saveDraft(taskId: string, draft: Draft): void {
  try {
    sessionStorage.setItem(storageKey(taskId), JSON.stringify(draft));
  } catch {
    // Storage full or blocked: the review still works, only a refresh loses the edits.
  }
}

export function clearDraft(taskId: string): void {
  try {
    sessionStorage.removeItem(storageKey(taskId));
  } catch {
    // nothing was stored
  }
}
