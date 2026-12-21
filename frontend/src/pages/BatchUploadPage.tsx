// F1: multi-file upload into a batch; file duplicates are shown as a toast and as a banner
// on the document row. Alerts stay until dismissed (dismissals persist across reloads).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { ApiError, createBatch, documentImageUrl, getBatch, uploadDocuments } from "../api/client";
import type { DocumentDetail, UploadedDocument, UploadErrorResponse } from "../api/types";
import DuplicateAlert from "../components/DuplicateAlert";

const DISMISSED_KEY = "docflow.dismissedDuplicateAlerts";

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
    <section>
      <h1>Upload documents</h1>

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
          <p>
            Adding to batch <code>{batch.data?.name ?? batchId}</code>{" "}
            <button type="button" onClick={startNewBatch}>
              Start a new batch
            </button>
          </p>
        ) : (
          <label>
            Batch name (optional){" "}
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
          </label>
        )}
        <label>
          Images (PNG or JPEG, up to 10 MB each, 50 per batch){" "}
          <input
            key={inputKey}
            type="file"
            multiple
            accept=".png,.jpg,.jpeg,image/png,image/jpeg"
            onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
          />
        </label>
        <button type="submit" disabled={files.length === 0 || upload.isPending}>
          {upload.isPending ? "Uploading…" : `Upload ${files.length || ""} file${files.length === 1 ? "" : "s"}`}
        </button>
      </form>

      {rejection && <UploadRejection rejection={rejection} />}

      {batchId && batch.isError && <p role="alert">Could not load batch: {String(batch.error)}</p>}
      {batch.data && (
        <>
          <h2>Documents ({batch.data.documents.length})</h2>
          <p className="status-counts">
            {Object.entries(batch.data.status_counts).map(([status, n]) => (
              <span key={status} className={`status status--${status}`}>
                {status} {n}
              </span>
            ))}
          </p>
          <table className="documents">
            <thead>
              <tr>
                <th>File</th>
                <th>Status</th>
                <th>Uploaded</th>
                <th>Image</th>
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
                />
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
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
}

function DocumentRow({ doc, showAlert, onDismiss, onViewOriginal }: RowProps) {
  return (
    <>
      <tr>
        <td>{doc.filename}</td>
        <td>
          <span className={`status status--${doc.status}`}>{doc.status}</span>
        </td>
        <td>{new Date(doc.created_at).toLocaleString()}</td>
        <td>
          {doc.has_image ? (
            <a href={documentImageUrl(doc.id)} target="_blank" rel="noreferrer">
              Open
            </a>
          ) : (
            "—"
          )}
        </td>
      </tr>
      {showAlert && doc.duplicate && (
        <tr className="documents__alert">
          <td colSpan={4}>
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
