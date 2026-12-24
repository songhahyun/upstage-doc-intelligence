// Display names for classification labels and review reasons (F2/F5).
import type { ClassificationLabel } from "./types";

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
LABEL_NAMES.others = "Other";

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
  return confidence == null ? "—" : `${Math.round(confidence * 100)}%`;
}
