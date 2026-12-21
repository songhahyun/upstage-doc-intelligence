// Mirrors backend/src/docflow/api/schemas.py (feature F1).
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
}

export interface BatchDetail extends Batch {
  status_counts: Record<string, number>;
  documents: DocumentDetail[];
}
