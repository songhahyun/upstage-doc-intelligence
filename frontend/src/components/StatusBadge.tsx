// Document status badge (DESIGN_SPEC §1 "Document / field statuses"). Display only: maps the
// backend DocumentStatus value to a readable label and a color tone.
export type Tone = "success" | "warning" | "error" | "progress" | "neutral";

const STATUS_STYLE: Record<string, { label: string; tone: Tone }> = {
  UPLOADED: { label: "Uploaded", tone: "progress" },
  DUPLICATE_FILE: { label: "Duplicate", tone: "warning" },
  CLASSIFYING: { label: "Classifying", tone: "progress" },
  CLASSIFICATION_REVIEW: { label: "Class needs review", tone: "warning" },
  DONE_UNSUPPORTED: { label: "Classified · no IE", tone: "neutral" },
  EXTRACTING: { label: "Extracting", tone: "progress" },
  EXTRACTION_REVIEW: { label: "Needs review", tone: "warning" },
  AUTO_APPROVED: { label: "Extracted", tone: "success" },
  CONFIRMED: { label: "Reviewed", tone: "neutral" },
  STORED: { label: "Done", tone: "success" },
  DISCARDED_DUPLICATE: { label: "Discarded duplicate", tone: "neutral" },
  FAILED: { label: "Failed", tone: "error" },
};

// Sort order for the Status column: what needs a person first, then running, then finished.
const STATUS_ORDER = [
  "CLASSIFICATION_REVIEW",
  "EXTRACTION_REVIEW",
  "FAILED",
  "UPLOADED",
  "CLASSIFYING",
  "EXTRACTING",
  "AUTO_APPROVED",
  "CONFIRMED",
  "STORED",
  "DONE_UNSUPPORTED",
  "DUPLICATE_FILE",
  "DISCARDED_DUPLICATE",
];

export function statusRank(status: string): number {
  const i = STATUS_ORDER.indexOf(status);
  return i === -1 ? STATUS_ORDER.length : i;
}

export function statusStyle(status: string): { label: string; tone: Tone } {
  return STATUS_STYLE[status] ?? { label: status, tone: "neutral" };
}

export default function StatusBadge({ status }: { status: string }) {
  const { label, tone } = statusStyle(status);
  return (
    <span className={`badge tone--${tone}`} title={status}>
      {label}
    </span>
  );
}
