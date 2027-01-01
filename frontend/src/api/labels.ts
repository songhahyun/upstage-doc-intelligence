// Display names for classification labels and review reasons (F2/F5).
import type { Classification, ClassificationLabel, RowField, StatementField } from "./types";

export const LABEL_CHOICES: { label: ClassificationLabel; name: string; hint: string }[] = [
  { label: "bank_statement", name: "Bank statement", hint: "Continues to information extraction" },
  { label: "invoice", name: "Invoice", hint: "Classify only" },
  { label: "receipt", name: "Receipt", hint: "Classify only" },
  { label: "passport", name: "Passport", hint: "Classify only" },
  { label: "others", name: "None of these", hint: "Not one of the four types" },
];

const LABEL_NAMES: Record<string, string> = Object.fromEntries(
  LABEL_CHOICES.map((c) => [c.label, c.name]),
);
LABEL_NAMES.others = "Others";

export function labelName(label: string | null | undefined): string {
  if (!label) return "—";
  return LABEL_NAMES[label] ?? label;
}

const REASON_TEXT: Record<string, string> = {
  low_confidence: "Low confidence",
  others: "Not one of the four types",
  unknown_label: "Unexpected label",
  missing_confidence: "No confidence returned",
  no_text: "No text detected",
  // Extraction review: one code per gate rule (design.md F4)
  ie_low_confidence: "Low extraction confidence",
  ocr_low_confidence: "Low OCR confidence",
  grounding_mismatch: "Differs from the OCR text",
  not_grounded: "Not found in the OCR text",
  invalid_format: "Invalid format",
  required_missing: "Required field missing",
  balance_mismatch: "Balance does not add up",
  deposit_total_mismatch: "Total deposits differ from credits",
  row_structure: "Row may be misread",
  row_misaligned: "Values from different lines",
};

export function reasonText(reason: string): string {
  return REASON_TEXT[reason] ?? reason;
}

export function percent(confidence: number | null | undefined): string {
  return confidence == null ? "—" : `${(confidence * 100).toFixed(1)}%`; // e.g. 99.2%
}

// Dates are always shown in English, whatever the browser locale (e.g. "Dec 24, 2026, 10:03:10 AM").
const DATE_TIME = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "medium" });

export function formatDateTime(iso: string): string {
  return DATE_TIME.format(new Date(iso));
}

/** Whole days a review task has been waiting, e.g. "3 days". */
export function waitingDays(since: string): string {
  const days = Math.floor((Date.now() - Date.parse(since)) / 86_400_000);
  return days < 1 ? "Less than a day" : days === 1 ? "1 day" : `${days} days`;
}

/** The class shown for a document: the final label, or the model's guess while in review. */
export function shownClass(cls: Classification | null): string | null {
  return cls?.label_final ?? cls?.label_model ?? null;
}

/** The model's confidence, or null when a reviewer chose the label (the score was for the
 * model's label, not necessarily the one shown). */
export function shownConfidence(cls: Classification | null): number | null {
  return cls && cls.label_source !== "human" ? cls.confidence : null;
}

export const FIELD_NAMES: Record<StatementField, string> = {
  owner_name: "Account holder",
  account_number: "Account number",
  balance: "Balance",
  opening_balance: "Opening balance",
  deposit_amount: "Total deposits",
  bank_name: "Bank name",
};

export const COLUMN_NAMES: Record<RowField, string> = {
  row_type: "Row type",
  date: "Date",
  description: "Description",
  debit: "Debit",
  credit: "Credit",
  balance: "Balance",
};

/** Highlight color group of a review reason; the most serious one wins. */
export type ReasonTone = "invalid" | "mismatch" | "misread" | "unsure";

export const REASON_TONES: { tone: ReasonTone; name: string }[] = [
  { tone: "invalid", name: "Invalid or missing" },
  { tone: "mismatch", name: "Does not add up" },
  { tone: "misread", name: "Row may be misread" },
  { tone: "unsure", name: "Reading unsure" },
];

const TONE_OF: Record<string, ReasonTone> = {
  invalid_format: "invalid",
  required_missing: "invalid",
  balance_mismatch: "mismatch",
  deposit_total_mismatch: "mismatch",
  row_structure: "misread",
  row_misaligned: "misread",
};

export function reasonTone(codes: string[]): ReasonTone | null {
  const tones = codes.map((c) => TONE_OF[c] ?? "unsure");
  return REASON_TONES.find((t) => tones.includes(t.tone))?.tone ?? null;
}
