// F5: pending review tasks across all batches, filterable by type (DESIGN_SPEC §4 gap 4).
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";

import { listReviewTasks } from "../api/client";
import { labelName, percent, reasonText } from "../api/labels";
import type { ReviewTask, ReviewType } from "../api/types";

const FILTERS: { value: ReviewType | null; name: string }[] = [
  { value: null, name: "All" },
  { value: "classification", name: "Classification" },
  { value: "extraction", name: "Extraction" },
];

export function reviewPath(task: Pick<ReviewTask, "id" | "type">): string {
  return `/review/${task.type}/${encodeURIComponent(task.id)}`;
}

export default function ReviewQueuePage() {
  const [params, setParams] = useSearchParams();
  const type = (params.get("type") as ReviewType | null) ?? null;

  const tasks = useQuery({
    queryKey: ["review-tasks", "pending", type],
    queryFn: () => listReviewTasks({ status: "pending", type: type ?? undefined }),
    refetchInterval: 5000,
  });

  return (
    <section className="page">
      <div className="page-header">
        <h1 className="page-title">Review queue</h1>
        <p className="page-lead">Documents the system was unsure about. Each one waits here until you decide.</p>
      </div>

      <div className="chips" role="group" aria-label="Filter by review type">
        {FILTERS.map((f) => (
          <button
            key={f.name}
            type="button"
            className="chip chip--button"
            aria-pressed={type === f.value}
            onClick={() => setParams(f.value ? { type: f.value } : {})}
          >
            {f.name}
          </button>
        ))}
      </div>

      {tasks.isError && (
        <div role="alert" className="alert alert--error">
          Could not load the review queue: {String(tasks.error)}
        </div>
      )}

      {tasks.data && (
        <section className="card" aria-labelledby="queue-title">
          <div className="card__header">
            <h2 id="queue-title" className="section-title">
              Waiting for review · {tasks.data.length}
            </h2>
          </div>
          {tasks.data.length === 0 ? (
            <p className="empty-state">Nothing to review. New uncertain documents will appear here.</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col" style={{ width: "34%" }}>File</th>
                    <th scope="col" style={{ width: "14%" }}>Type</th>
                    <th scope="col" style={{ width: "22%" }}>Why</th>
                    <th scope="col" style={{ width: "18%" }}>Model says</th>
                    <th scope="col" style={{ width: "12%" }}>
                      <span className="visually-hidden">Action</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {tasks.data.map((t) => (
                    <tr key={t.id}>
                      <th scope="row">
                        <span className="cell-title">{t.document.filename}</span>
                        <span className="meta">
                          Batch {t.document.batch_id} · {new Date(t.created_at).toLocaleString()}
                        </span>
                      </th>
                      <td className="cell-muted">{t.type === "classification" ? "Class" : "Fields"}</td>
                      <td>
                        <span className="chips">
                          {t.reasons.map((r) => (
                            <span key={r} className="badge tone--warning">
                              {reasonText(r)}
                            </span>
                          ))}
                        </span>
                      </td>
                      <td className="cell-muted">
                        {t.document.classification
                          ? `${labelName(t.document.classification.label_model)} · ${percent(t.document.classification.confidence)}`
                          : "—"}
                      </td>
                      <td>
                        <Link className="btn btn--soft btn--sm" to={reviewPath(t)}>
                          {t.type === "classification" ? "Set class" : "Review"}
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </section>
  );
}
