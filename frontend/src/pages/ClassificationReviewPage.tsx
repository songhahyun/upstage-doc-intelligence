// F5: classification review. Image on the left, label choices on the right, model label and
// confidence shown. Keys 1–5 pick a label. After a decision the next pending task opens.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { documentImageUrl, getReviewTask, listReviewTasks, resolveClassification } from "../api/client";
import { LABEL_CHOICES, labelName, percent, reasonText, waitingDays } from "../api/labels";
import type { ClassificationLabel } from "../api/types";
import StatusBadge from "../components/StatusBadge";
import { reviewPath } from "./ReviewQueuePage";

export default function ClassificationReviewPage() {
  const { taskId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const task = useQuery({ queryKey: ["review-task", taskId], queryFn: () => getReviewTask(taskId) });
  const pending = task.data?.status === "pending" && task.data.type === "classification";

  const decide = useMutation({
    mutationFn: (label: ClassificationLabel) => resolveClassification(taskId, label),
    onSuccess: async () => {
      void queryClient.invalidateQueries({ queryKey: ["review-tasks"] });
      void queryClient.invalidateQueries({ queryKey: ["batch"] });
      const next = (await listReviewTasks({ type: "classification", status: "pending" })).find(
        (t) => t.id !== taskId,
      );
      navigate(next ? reviewPath(next) : "/review");
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["review-task", taskId] }),
  });

  useEffect(() => {
    if (!pending) return;
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (e.altKey || e.ctrlKey || e.metaKey || target?.closest("input, textarea, select")) return;
      const choice = LABEL_CHOICES[Number(e.key) - 1];
      if (choice && !decide.isPending) decide.mutate(choice.label);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pending, decide]);

  if (task.isError) {
    return (
      <section className="page">
        <BackLink />
        <div role="alert" className="alert alert--error">
          Could not load the review task: {String(task.error)}
        </div>
      </section>
    );
  }
  if (!task.data) return <section className="page" aria-busy="true" />;

  const t = task.data;
  const doc = t.document;
  const cls = doc.classification;

  return (
    <section className="page page--wide">
      <BackLink />
      <div className="page-header">
        <h1 className="page-title">Set class</h1>
        <p className="page-lead">
          {doc.filename} · batch {doc.batch_id}
        </p>
      </div>

      <div className="review-layout">
        <div className="doc-viewer">
          {doc.has_image ? (
            <img src={documentImageUrl(doc.id)} alt={`Uploaded document ${doc.filename}`} />
          ) : (
            <p className="empty-state">The image is no longer available.</p>
          )}
        </div>

        <div className="review-panel">
          <section className="card card--padded" aria-labelledby="model-title">
            <h2 id="model-title" className="section-title">
              What the model said
            </h2>
            <dl className="facts">
              <dt>Label</dt>
              <dd>{cls?.label_model ? labelName(cls.label_model) : "No label (no text found)"}</dd>
              <dt>Confidence</dt>
              <dd>{percent(cls?.confidence)}</dd>
              {pending && (
                <>
                  <dt>Waiting</dt>
                  <dd>{waitingDays(t.created_at)}</dd>
                </>
              )}
              <dt>Sent to review</dt>
              <dd className="chips">
                {t.reasons.map((r) => (
                  <span key={r} className="badge tone--warning">
                    {reasonText(r)}
                  </span>
                ))}
              </dd>
            </dl>
          </section>

          {pending ? (
            <section className="card card--padded" aria-labelledby="choose-title">
              <h2 id="choose-title" className="section-title">
                Choose the document type
              </h2>
              <div className="choice-list">
                {LABEL_CHOICES.map((c, i) => (
                  <button
                    key={c.label}
                    type="button"
                    className="choice"
                    aria-keyshortcuts={String(i + 1)}
                    disabled={decide.isPending}
                    onClick={() => decide.mutate(c.label)}
                  >
                    <kbd>{i + 1}</kbd>
                    <span className="choice__body">
                      <span className="choice__name">
                        {c.name}
                        {cls?.label_model === c.label && <span className="badge tone--neutral">Model's pick</span>}
                      </span>
                      <span className="meta">{c.hint}</span>
                    </span>
                  </button>
                ))}
              </div>
              {decide.isError && (
                <div role="alert" className="alert alert--error">
                  Could not save: {String(decide.error)}
                </div>
              )}
            </section>
          ) : (
            <div role="status" className="alert alert--info">
              <span>
                Already decided: <strong>{labelName(cls?.label_final)}</strong>
                {cls?.label_source === "human" ? " (by a reviewer)" : ""}.
              </span>
              <StatusBadge status={doc.status} />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

function BackLink() {
  return (
    <Link to="/review" className="back-link">
      ← Review queue
    </Link>
  );
}
