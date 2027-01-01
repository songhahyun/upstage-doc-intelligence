import type {
  BatchDetail,
  ClassificationDecisionResult,
  ClassificationLabel,
  ExtractionDecision,
  ExtractionDecisionResult,
  RetryResult,
  ReviewStatus,
  ReviewTask,
  ReviewTaskDetail,
  ReviewType,
  UploadErrorResponse,
  UploadResponse,
} from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly body: unknown,
  ) {
    super(message);
  }

  /** The structured body of a rejected upload, if this is one. */
  get uploadErrors(): UploadErrorResponse | null {
    const b = this.body as Partial<UploadErrorResponse> | null;
    return this.status === 422 && b && Array.isArray(b.errors) ? (b as UploadErrorResponse) : null;
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, init);
  if (!res.ok) {
    const body: unknown = await res.json().catch(() => null);
    const detail = (body as { detail?: unknown; message?: unknown } | null) ?? {};
    const message =
      typeof detail.message === "string"
        ? detail.message
        : typeof detail.detail === "string"
          ? detail.detail
          : `${res.status} ${res.statusText}`;
    throw new ApiError(res.status, message, body);
  }
  return (await res.json()) as T;
}

function filesForm(files: File[]): FormData {
  const form = new FormData();
  for (const file of files) form.append("files", file, file.name);
  return form;
}

/** Create a batch with its first files. A rejected upload creates no batch. */
export function createBatch(files: File[], name?: string): Promise<UploadResponse> {
  const form = filesForm(files);
  if (name) form.append("name", name);
  return api<UploadResponse>("/batches", { method: "POST", body: form });
}

/** Add files to an existing batch. */
export function uploadDocuments(batchId: string, files: File[]): Promise<UploadResponse> {
  return api<UploadResponse>(`/batches/${encodeURIComponent(batchId)}/documents`, {
    method: "POST",
    body: filesForm(files),
  });
}

export function getBatch(batchId: string): Promise<BatchDetail> {
  return api<BatchDetail>(`/batches/${encodeURIComponent(batchId)}`);
}

export function documentImageUrl(documentId: string): string {
  return `/api/documents/${encodeURIComponent(documentId)}/image`;
}

export function retryDocument(documentId: string): Promise<RetryResult> {
  return api<RetryResult>(`/documents/${encodeURIComponent(documentId)}/retry`, { method: "POST" });
}

export interface ReviewTaskFilter {
  type?: ReviewType;
  status?: ReviewStatus;
  batch_id?: string;
}

export function listReviewTasks(filter: ReviewTaskFilter = {}): Promise<ReviewTask[]> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filter)) if (value) params.set(key, value);
  const query = params.toString();
  return api<ReviewTask[]>(`/review/tasks${query ? `?${query}` : ""}`);
}

export function getReviewTask(taskId: string): Promise<ReviewTaskDetail> {
  return api<ReviewTaskDetail>(`/review/tasks/${encodeURIComponent(taskId)}`);
}

export function resolveClassification(
  taskId: string,
  label: ClassificationLabel,
): Promise<ClassificationDecisionResult> {
  return api<ClassificationDecisionResult>(
    `/review/tasks/${encodeURIComponent(taskId)}/classification`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label }),
    },
  );
}

/** Check, confirm or discard. A confirmation with invalid values is refused (422). */
export function resolveExtraction(
  taskId: string,
  decision: ExtractionDecision,
): Promise<ExtractionDecisionResult> {
  return api<ExtractionDecisionResult>(`/review/tasks/${encodeURIComponent(taskId)}/extraction`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(decision),
  });
}
