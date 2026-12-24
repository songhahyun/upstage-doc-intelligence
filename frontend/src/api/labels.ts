// Display names for classification labels and review reasons (F2/F5).
import type { Classification, ClassificationLabel } from "./types";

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

/** The class shown for a document: the final label, or the model's guess while in review. */
export function shownClass(cls: Classification | null): string | null {
  return cls?.label_final ?? cls?.label_model ?? null;
}

/** The model's confidence, or null when a reviewer chose the label (the score was for the
 * model's label, not necessarily the one shown). */
export function shownConfidence(cls: Classification | null): number | null {
  return cls && cls.label_source !== "human" ? cls.confidence : null;
}
