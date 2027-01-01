// F5: pending review tasks across all batches, filterable by type (DESIGN_SPEC §4 gap 4).
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { listReviewTasks } from "../api/client";
import { formatDateTime, labelName, percent, reasonText, waitingDays } from "../api/labels";
import type { ReviewTask, ReviewType } from "../api/types";
import SortHeader, { nextSort, sortRows, type SortState } from "../components/SortHeader";

const FILTERS: { value: ReviewType | null; name: string }[] = [
  { value: null, name: "All" },
  { value: "classification", name: "Classification" },
  { value: "extraction", name: "Extraction" },
];

type SortKey = "type" | "why" | "class" | "confidence" | "waiting";

function sortValue(task: ReviewTask, key: SortKey): string | number | null {
  const cls = task.document.classification;
  switch (key) {
    case "type":
      return task.type;
    case "why":
      return task.reasons.length ? task.reasons.map(reasonText).join(", ") : null;
    case "class":
      return cls?.label_model ? labelName(cls.label_model) : null;
    case "confidence":
      return cls?.confidence ?? null;
    case "waiting":
      return Date.parse(task.created_at);
  }
}

const COLUMNS: [SortKey, string, string][] = [
  ["type", "Type", "9%"],
  ["why", "Why", "20%"],
  ["class", "Model class", "13%"],
  ["confidence", "Confidence", "11%"],
  ["waiting", "Waiting", "15%"],
];

export function reviewPath(task: Pick<ReviewTask, "id" | "type">): string {
  return `/review/${task.type}/${encodeURIComponent(task.id)}`;
}

export default function ReviewQueuePage() {
  const [params, setParams] = useSearchParams();
  const type = (params.get("type") as ReviewType | null) ?? null;
  const [sort, setSort] = useState<SortState<SortKey> | null>(null);

  const tasks = useQuery({
    queryKey: ["review-tasks", "pending", type],
    queryFn: () => listReviewTasks({ status: "pending", type: type ?? undefined }),
    refetchInterval: 5000,
  });

  return (
    <section className="page page--wide">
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
              <table className="data-table data-table--wrap">
                <thead>
                  <tr>
                    <th scope="col" style={{ width: "22%" }}>File</th>
                    {COLUMNS.map(([key, name, width]) => (
                      <SortHeader key={key} sortKey={key} sort={sort} onSort={(k) => setSort((s) => nextSort(s, k))} width={width}>
                        {name}
                      </SortHeader>
                    ))}
                    <th scope="col" style={{ width: "10%" }}>
                      <span className="visually-hidden">Action</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {sortRows(tasks.data, sort, sortValue).map((t) => (
                    <tr key={t.id}>
                      <th scope="row">
                        <span className="cell-title">{t.document.filename}</span>
                        <span className="meta">Batch {t.document.batch_id}</span>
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
                      <td className="cell-muted">{labelName(t.document.classification?.label_model)}</td>
                      <td className="cell-muted">{percent(t.document.classification?.confidence)}</td>
                      <td>
                        <span className="cell-title">{waitingDays(t.created_at)}</span>
                        <span className="meta">since {formatDateTime(t.created_at)}</span>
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
