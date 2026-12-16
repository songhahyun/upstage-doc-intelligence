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
