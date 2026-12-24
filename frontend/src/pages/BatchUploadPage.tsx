// F1: multi-file upload into a batch; file duplicates are shown as a toast and as a banner
// on the document row. Alerts stay until dismissed (dismissals persist across reloads).
// F2: new files are classified in the background; the table polls until that is done and
// links documents that need a class decision to the review page.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import {
  ApiError,
  createBatch,
  documentImageUrl,
  getBatch,
  retryDocument,
  uploadDocuments,
} from "../api/client";
import { labelName, percent } from "../api/labels";
import type { BatchDetail, DocumentDetail, UploadedDocument, UploadErrorResponse } from "../api/types";
import DuplicateAlert from "../components/DuplicateAlert";
import StatusBadge, { statusStyle } from "../components/StatusBadge";

const DISMISSED_KEY = "docflow.dismissedDuplicateAlerts";
// Statuses that change on their own, so the batch is polled while any document has one.
const RUNNING = new Set(["UPLOADED", "CLASSIFYING"]);

function isRunning(batch: BatchDetail | undefined): boolean {
  return batch?.documents.some((d) => RUNNING.has(d.status)) ?? false;
}

function loadDismissed(): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(DISMISSED_KEY) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}

function useDismissed() {
  const [dismissed, setDismissed] = useState<Set<string>>(loadDismissed);
  const dismiss = (id: string) =>
    setDismissed((prev) => {
      const next = new Set(prev).add(id);
      localStorage.setItem(DISMISSED_KEY, JSON.stringify([...next]));
      return next;
    });
  return { dismissed, dismiss };
}

export default function BatchUploadPage() {
  const [params, setParams] = useSearchParams();
  const batchId = params.get("batch");
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [name, setName] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [inputKey, setInputKey] = useState(0); // remount the file input to clear it
  const [toasts, setToasts] = useState<UploadedDocument[]>([]);
  const [rejection, setRejection] = useState<UploadErrorResponse | string | null>(null);
  const { dismissed, dismiss } = useDismissed();

  const batch = useQuery({
    queryKey: ["batch", batchId],
    queryFn: () => getBatch(batchId!),
    enabled: batchId !== null,
    refetchInterval: (query) => (isRunning(query.state.data) ? 1500 : false),
  });

  const retry = useMutation({
    mutationFn: retryDocument,
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["batch", batchId] }),
  });

  const upload = useMutation({
    mutationFn: async () => {
      const id = batchId ?? (await createBatch(name.trim() || undefined)).id;
      try {
        return await uploadDocuments(id, files);
      } finally {
        if (id !== batchId) setParams({ batch: id });
      }
    },
    onMutate: () => setRejection(null),
    onSuccess: (res) => {
      setFiles([]);
      setInputKey((k) => k + 1);
      setToasts((prev) => [...prev, ...res.documents.filter((d) => d.duplicate)]);
      void queryClient.invalidateQueries({ queryKey: ["batch", res.batch_id] });
    },
    onError: (err) => {
      setRejection(err instanceof ApiError ? (err.uploadErrors ?? err.message) : String(err));
    },
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (files.length > 0) upload.mutate();
  };

  const startNewBatch = () => {
    setParams({});
    setToasts([]);
    setRejection(null);
    setName("");
  };

  const dismissToast = (id: string) => setToasts((prev) => prev.filter((t) => t.id !== id));
  const viewOriginal = (matchedBatchId: string) => navigate(`/?batch=${matchedBatchId}`);

  return (
    <section className="page">
      <div className="page-header">
        <h1 className="page-title">Upload documents</h1>
        <p className="page-lead">Add up to 50 images to a batch. Files you already uploaded are detected and skipped.</p>
      </div>

      <div className="toasts" aria-live="polite">
        {toasts.map((t) => (
          <DuplicateAlert
            key={t.id}
            filename={t.filename}
            info={t.duplicate!}
            onViewOriginal={() => viewOriginal(t.duplicate!.matched_batch_id)}
            onDismiss={() => dismissToast(t.id)}
          />
        ))}
      </div>

      <form className="upload-form" onSubmit={onSubmit}>
        {batchId ? (
          <div className="batch-banner">
            <span>
              Adding to batch <strong>{batch.data?.name ?? batchId}</strong>
            </span>
            <button type="button" className="btn btn--soft btn--sm" onClick={startNewBatch}>
              Start a new batch
            </button>
          </div>
        ) : (
          <label className="field">
            <span className="field__label">Batch name (optional)</span>
            <input
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={200}
              placeholder="e.g. December statements"
            />
          </label>
        )}

        <label className="dropzone">
          <span className="dropzone__icon">
            <svg aria-hidden="true" width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="var(--accent-text)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 16V4" />
              <path d="M7 9l5-5 5 5" />
              <path d="M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3" />
            </svg>
          </span>
          <span className="dropzone__title">Browse files to upload</span>
          <span className="dropzone__hint">PNG or JPEG · up to 10 MB each · 50 per batch</span>
          <input
            key={inputKey}
            className="visually-hidden"
            type="file"
            multiple
            aria-label="Choose files"
            accept=".png,.jpg,.jpeg,image/png,image/jpeg"
            onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
          />
        </label>

        {files.length > 0 && (
          <section className="card" aria-label="Selected files">
            <div className="card__header">
              <h2 className="section-title">
                {files.length} file{files.length === 1 ? "" : "s"} ready
              </h2>
            </div>
            <ul className="file-list">
              {files.map((f, i) => (
                <li key={`${f.name}-${i}`} className="file-row">
                  <span className="file-row__ext" aria-hidden="true">
                    {fileExt(f.name)}
                  </span>
                  <span className="file-row__body">
                    <span className="file-row__name">{f.name}</span>
                    <span className="meta">{formatBytes(f.size)}</span>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}

        <div className="action-bar">
          <div className="action-bar__summary">
            <span className="action-bar__total">
              {files.length} file{files.length === 1 ? "" : "s"} · {formatBytes(files.reduce((n, f) => n + f.size, 0))}
            </span>
            <span className="meta">{batchId ? "Files are added to the current batch" : "A new batch is created on upload"}</span>
          </div>
          <button type="submit" className="btn btn--primary btn--lg" disabled={files.length === 0 || upload.isPending}>
            {upload.isPending ? "Uploading…" : `Upload ${files.length || ""} file${files.length === 1 ? "" : "s"}`}
          </button>
        </div>
      </form>

      {rejection && <UploadRejection rejection={rejection} />}

      {batchId && batch.isError && (
        <div role="alert" className="alert alert--error">
          Could not load batch: {String(batch.error)}
        </div>
      )}
      {batch.data && (
        <section className="card" aria-labelledby="documents-title">
          <div className="card__header">
            <h2 id="documents-title" className="section-title">
              Documents · {batch.data.documents.length}
            </h2>
            <p className="chips">
              {Object.entries(batch.data.status_counts).map(([status, n]) => (
                <span key={status} className={`chip tone--${statusStyle(status).tone}`}>
                  {statusStyle(status).label} <span className="chip__count">{n}</span>
                </span>
              ))}
            </p>
          </div>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col" style={{ width: "34%" }}>File</th>
                  <th scope="col" style={{ width: "20%" }}>Status</th>
                  <th scope="col" style={{ width: "22%" }}>Class</th>
                  <th scope="col" style={{ width: "14%" }}>Uploaded</th>
                  <th scope="col" style={{ width: "10%" }}>Image</th>
                </tr>
              </thead>
              <tbody>
                {batch.data.documents.map((d) => (
                  <DocumentRow
                    key={d.id}
                    doc={d}
                    showAlert={d.duplicate !== null && !dismissed.has(d.id)}
                    onDismiss={() => dismiss(d.id)}
                    onViewOriginal={viewOriginal}
                    onRetry={() => retry.mutate(d.id)}
                    retrying={retry.isPending && retry.variables === d.id}
                  />
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </section>
  );
}

function fileExt(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1, dot + 5).toUpperCase() : "FILE";
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function UploadRejection({ rejection }: { rejection: UploadErrorResponse | string }) {
  if (typeof rejection === "string") {
    return (
      <div role="alert" className="alert alert--error">
        Upload failed: {rejection}
      </div>
    );
  }
  return (
    <div role="alert" className="alert alert--error">
      <div>
        <strong>{rejection.message}</strong>
        {rejection.errors.length > 0 && (
          <ul>
            {rejection.errors.map((e, i) => (
              <li key={i}>
                {e.filename}: {e.message}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

interface RowProps {
  doc: DocumentDetail;
  showAlert: boolean;
  onDismiss: () => void;
  onViewOriginal: (batchId: string) => void;
  onRetry: () => void;
  retrying: boolean;
}

function DocumentRow({ doc, showAlert, onDismiss, onViewOriginal, onRetry, retrying }: RowProps) {
  const cls = doc.classification;
  return (
    <>
      <tr>
        <th scope="row">{doc.filename}</th>
        <td>
          <span className="cell-stack">
            <StatusBadge status={doc.status} />
            {doc.pending_review_task_id && doc.status === "CLASSIFICATION_REVIEW" && (
              <Link to={`/review/classification/${encodeURIComponent(doc.pending_review_task_id)}`}>Set class</Link>
            )}
            {doc.status === "FAILED" && (
              <>
                <span className="meta">{doc.error_code}</span>
                <button type="button" className="btn btn--ghost btn--sm" onClick={onRetry} disabled={retrying}>
                  {retrying ? "Retrying…" : "Retry"}
                </button>
              </>
            )}
          </span>
        </td>
        <td className="cell-muted">
          {cls?.label_final
            ? `${labelName(cls.label_final)}${cls.label_source === "human" ? " · set by you" : ` · ${percent(cls.confidence)}`}`
            : cls?.label_model
              ? `${labelName(cls.label_model)}? · ${percent(cls.confidence)}`
              : "—"}
        </td>
        <td className="cell-muted">{new Date(doc.created_at).toLocaleString()}</td>
        <td>
          {doc.has_image ? (
            <a href={documentImageUrl(doc.id)} target="_blank" rel="noreferrer">
              Open
            </a>
          ) : (
            <span className="cell-muted">—</span>
          )}
        </td>
      </tr>
      {showAlert && doc.duplicate && (
        <tr className="data-table__alert">
          <td colSpan={5}>
            <DuplicateAlert
              filename={doc.filename}
              info={doc.duplicate}
              onViewOriginal={() => onViewOriginal(doc.duplicate!.matched_batch_id)}
              onDismiss={onDismiss}
            />
          </td>
        </tr>
      )}
    </>
  );
}
