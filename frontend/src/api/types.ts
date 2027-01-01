// Mirrors backend/src/docflow/api/schemas.py.
export type DuplicateKind = "file" | "content_full" | "content_partial";

export interface OverlapInfo {
  total: number;
  existing: number;
  new: number;
}

export interface DuplicateInfo {
  kind: DuplicateKind;
  matched_document_id: string;
  matched_batch_id: string;
  matched_filename: string;
  matched_at: string;
  overlap: OverlapInfo | null;
  cost_saved_usd: number | null;
}

export interface UploadedDocument {
  id: string;
  filename: string;
  status: string;
  duplicate: DuplicateInfo | null;
}

export interface UploadResponse {
  batch_id: string;
  documents: UploadedDocument[];
}

export interface FileError {
  filename: string;
  code: string;
  message: string;
}

// Body of a rejected upload (HTTP 422); nothing from the request was stored.
export interface UploadErrorResponse {
  message: string;
  errors: FileError[];
}

export interface Batch {
  id: string;
  name: string | null;
  created_at: string;
}

export interface DocumentDetail {
  id: string;
  batch_id: string;
  filename: string;
  status: string;
  created_at: string;
  has_image: boolean;
  duplicate: DuplicateInfo | null;
  classification: Classification | null;
  failed_stage: string | null;
  error_code: string | null;
  pending_review_task_id: string | null;
}

// F2 result; label_final is null while the document waits for review.
export interface Classification {
  label_model: string | null;
  confidence: number | null;
  label_final: string | null;
  label_source: "model" | "human" | null;
}

export interface BatchDetail extends Batch {
  status_counts: Record<string, number>;
  documents: DocumentDetail[];
}

// --- review (F5) ---
export type ReviewType = "classification" | "extraction";
export type ReviewStatus = "pending" | "resolved" | "discarded";
// The four labels plus "others" ("none of these"), which ends without extraction.
export type ClassificationLabel = "invoice" | "receipt" | "passport" | "bank_statement" | "others";

export interface ReviewTask {
  id: string;
  type: ReviewType;
  status: ReviewStatus;
  reasons: string[];
  created_at: string;
  resolved_at: string | null;
  document: DocumentDetail;
}

export type StatementField = "owner_name" | "account_number" | "opening_balance" | "balance" | "deposit_amount" | "bank_name";
export type RowField = "row_type" | "date" | "description" | "debit" | "credit" | "balance";

export interface ValueFlag {
  code: string;
  detail: string;
}

/** A value with its evidence; `value` is unmasked. */
export interface ExtractedValue<Name extends string = string> {
  name: Name;
  value: string;
  ie_confidence: "high" | "low" | null;
  ocr_confidence: number | null;
  page: number | null;
  boxes: [number, number, number, number][]; // x0, y0, x1, y1, 0–1 of the page
  flags: ValueFlag[];
}

export interface ExtractedRow {
  index: number;
  date_carried: boolean; // no date printed: `date` is empty and the row takes the one above
  cells: ExtractedValue<RowField>[];
}

export interface Extraction {
  fields: ExtractedValue<StatementField>[];
  rows: ExtractedRow[];
}

/** `extraction` is set while an extraction task is pending and its values have not expired. */
export interface ReviewTaskDetail extends ReviewTask {
  extraction: Extraction | null;
  can_discard: boolean;
}

export type StatementRowInput = Record<RowField, string> & { source_row: number | null };

export interface StatementValues {
  fields: Record<StatementField, string>;
  rows: StatementRowInput[];
  dayfirst: boolean | null; // how to read 03/05/2018; null: let the server decide
}

export type ExtractionDecision =
  | { action: "check" | "confirm"; values: StatementValues }
  | { action: "discard" };

export interface ValueIssue extends ValueFlag {
  path: string; // "balance" or "transactions[3].credit", counting the submitted rows
  blocking: boolean;
}

export interface ExtractionCheck {
  issues: ValueIssue[];
  balances_checked: number;
  date_order_unclear: boolean;
}

export interface ExtractionDecisionResult {
  document_status: string;
  check: ExtractionCheck | null;
}

export interface ClassificationDecisionResult {
  task: ReviewTask;
  document_status: string;
}

export interface RetryResult {
  document_id: string;
  status: string;
}
