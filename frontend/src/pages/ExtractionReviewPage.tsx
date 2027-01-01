// F5: extraction review. Original image with word highlights on the left, editable fields and
// transactions on the right. The server re-checks the values after every edit.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError, documentImageUrl, getReviewTask, listReviewTasks, resolveExtraction } from "../api/client";
import { COLUMN_NAMES, FIELD_NAMES, reasonTone, waitingDays } from "../api/labels";
import type { Extraction, ReviewTaskDetail, RowField, StatementField } from "../api/types";
import ConfidenceBadge from "../components/ConfidenceBadge";
import DocumentViewer, { type Highlight } from "../components/DocumentViewer";
import FieldEditor, { ModelValue, ReasonList } from "../components/FieldEditor";
import StatusBadge from "../components/StatusBadge";
import TransactionTable from "../components/TransactionTable";
import {
  cellId,
  clearDraft,
  emptyRow,
  indexEvidence,
  indexIssues,
  initialDraft,
  loadDraft,
  openReasons,
  ROW_FIELDS,
  saveDraft,
  toValues,
  type Draft,
  type DraftRow,
  type ValueId,
} from "../review/draft";
import { reviewPath } from "./ReviewQueuePage";

export default function ExtractionReviewPage() {
  const { taskId = "" } = useParams();
  const task = useQuery({
    queryKey: ["review-task", taskId],
    queryFn: () => getReviewTask(taskId),
    refetchOnWindowFocus: false,
  });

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
  if (t.extraction) return <Review key={t.id} task={t} extraction={t.extraction} />;

  const open = t.status === "pending" && t.type === "extraction";
  return (
    <section className="page">
      <BackLink />
      <div className="page-header">
        <h1 className="page-title">Review fields</h1>
        <p className="page-lead">{t.document.filename}</p>
      </div>
      <div role="status" className={`alert ${open ? "alert--warning" : "alert--info"}`}>
        {open
          ? "The extracted values are no longer available, so this document cannot be reviewed."
          : t.type !== "extraction"
            ? "This document is waiting for its class, not for field review."
            : t.status === "discarded"
              ? "This document was discarded as a duplicate."
              : "This document has already been reviewed."}
        <StatusBadge status={t.document.status} />
      </div>
    </section>
  );
}

function Review({ task, extraction }: { task: ReviewTaskDetail; extraction: Extraction }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const doc = task.document;

  const original = useMemo(() => initialDraft(extraction), [extraction]);
  const evidence = useMemo(() => indexEvidence(extraction), [extraction]);
  const [draft, setDraft] = useState<Draft>(() => loadDraft(task.id) ?? original);
  const [selected, setSelected] = useState<ValueId | null>(null);
  const [onlyFlagged, setOnlyFlagged] = useState(false);

  const changed = JSON.stringify(toValues(draft)) !== JSON.stringify(toValues(original));
  const settled = useDebounced(draft, 400);

  // --- live check ---
  const check = useQuery({
    queryKey: ["extraction-check", task.id, settled],
    queryFn: async () => {
      const result = await resolveExtraction(task.id, { action: "check", values: toValues(settled) });
      return { check: result.check!, draft: settled };
    },
    placeholderData: keepPreviousData,
    gcTime: 0, // the key holds personal data
    refetchOnWindowFocus: false,
    retry: false,
  });
  const upToDate = settled === draft && check.isSuccess && !check.isPlaceholderData && !check.isFetching;
  const issues = useMemo(
    () => (check.data ? indexIssues(check.data.check, check.data.draft) : null),
    [check.data],
  );
  const blocking = check.data?.check.issues.filter((i) => i.blocking).length ?? 0;
  const warnings = (check.data?.check.issues.length ?? 0) - blocking;

  const valueOf = (id: ValueId): string => {
    const [key, name] = id.split(".");
    if (!name) return draft.fields[key as StatementField];
    return draft.rows.find((r) => r.key === key)?.cells[name as RowField] ?? "";
  };
  const isEdited = (id: ValueId) => valueOf(id).trim() !== (evidence.get(id)?.value ?? "").trim();
  const reasonsOf = (id: ValueId) => openReasons(evidence.get(id), isEdited(id), issues, id);
  const needsLook = (id: ValueId) => reasonsOf(id).length > 0;

  const liveRows = draft.rows.filter((r) => !r.removed);
  const ids = [
    ...extraction.fields.map((f) => f.name as ValueId),
    ...liveRows.flatMap((r) => ROW_FIELDS.map((name) => cellId(r, name))),
  ];
  const open = ids.filter(needsLook);
  // Filtered by what was flagged at first too, so a value does not vanish while it is fixed.
  const flagged = (id: ValueId) => needsLook(id) || (evidence.get(id)?.flags.length ?? 0) > 0;
  const rowVisible = (r: DraftRow) =>
    !onlyFlagged || r.source_row === null || ROW_FIELDS.some((n) => flagged(cellId(r, n)));

  // --- editing ---
  const update = (next: Draft) => {
    setDraft(next);
    saveDraft(task.id, next);
  };
  const setField = (name: StatementField, value: string) =>
    update({ ...draft, fields: { ...draft.fields, [name]: value } });
  const setCell = (key: string, name: RowField, value: string) =>
    update({
      ...draft,
      rows: draft.rows.map((r) => (r.key === key ? { ...r, cells: { ...r.cells, [name]: value } } : r)),
    });
  const toggleRemoved = (key: string) =>
    update({
      ...draft,
      rows: draft.rows.flatMap((r) => {
        if (r.key !== key) return [r];
        return r.source_row === null ? [] : [{ ...r, removed: !r.removed }];
      }),
    });
  const insertBelow = (key: string | null) => {
    const row = emptyRow();
    const at = key === null ? draft.rows.length : draft.rows.findIndex((r) => r.key === key) + 1;
    update({ ...draft, rows: [...draft.rows.slice(0, at), row, ...draft.rows.slice(at)] });
    focusValue(cellId(row, "date"));
  };
  const reset = () => {
    setDraft(original);
    clearDraft(task.id);
  };

  const selectFromImage = (id: ValueId) => {
    setSelected(id);
    if (!flagged(id)) setOnlyFlagged(false);
    focusValue(id);
  };

  // --- image ---
  const highlights: Highlight[] = ids.flatMap((id) => {
    const found = evidence.get(id);
    if (!found || found.page !== 1 || !found.boxes.length) return [];
    return [{ id, label: nameOf(id, draft), tone: reasonTone(reasonsOf(id).map((r) => r.code)), boxes: found.boxes }];
  });

  // --- decision ---
  const queue = useQuery({
    queryKey: ["review-tasks", "pending", "extraction"],
    queryFn: () => listReviewTasks({ type: "extraction", status: "pending" }),
  });
  const position = queue.data?.findIndex((t) => t.id === task.id) ?? -1;
  const neighbor = (step: number) => (position < 0 ? undefined : queue.data?.[position + step]);

  const decide = useMutation({
    mutationFn: (action: "confirm" | "discard") =>
      resolveExtraction(task.id, action === "confirm" ? { action, values: toValues(draft) } : { action }),
    onSuccess: async () => {
      clearDraft(task.id);
      const next = await listReviewTasks({ type: "extraction", status: "pending" }).catch(() => []);
      const after = next.find((t) => t.created_at >= task.created_at) ?? next[0];
      navigate(after ? reviewPath(after) : "/review");
      void queryClient.invalidateQueries({ queryKey: ["review-tasks"] });
      void queryClient.invalidateQueries({ queryKey: ["batch"] });
      queryClient.removeQueries({ queryKey: ["review-task", task.id] });
    },
  });

  const canApprove = upToDate && !check.isError && blocking === 0 && !decide.isPending;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Enter" || !(e.ctrlKey || e.metaKey) || e.repeat || !canApprove) return;
      e.preventDefault();
      decide.mutate("confirm");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [canApprove, decide]);

  const selectedEvidence = selected?.includes(".") ? evidence.get(selected) : undefined;
  const selectedRow = draft.rows.find((r) => r.key === selected?.split(".")[0]);

  return (
    <section className="page page--full">
      <header className="review-bar">
        <div className="review-bar__title">
          <BackLink />
          <h1 className="section-title">{doc.filename}</h1>
          <span className="meta" data-testid="open-count">
            Bank statement · {open.length === 0 ? "nothing left to check" : `${plural(open.length, "value")} to check`}
            {" · "}waiting {waitingDays(task.created_at).toLowerCase()}
          </span>
        </div>
        {position >= 0 && queue.data && (
          <nav className="pager" aria-label="Documents to review">
            <PagerLink task={neighbor(-1)} label="Previous document" text="‹" />
            <span className="meta">
              {position + 1} of {queue.data.length}
            </span>
            <PagerLink task={neighbor(1)} label="Next document" text="›" />
          </nav>
        )}
      </header>

      <div className="extraction-layout">
        <DocumentViewer
          src={doc.has_image ? documentImageUrl(doc.id) : null}
          alt={`Uploaded document ${doc.filename}`}
          highlights={highlights}
          selected={selected}
          onSelect={selectFromImage}
        />

        <div className="extraction-panel">
          <div className="extraction-panel__body">
            <div className="panel-head">
              <h2 className="section-title">Extracted fields</h2>
              <div className="chips" role="group" aria-label="Filter values">
                <button type="button" className="chip chip--button" aria-pressed={!onlyFlagged} onClick={() => setOnlyFlagged(false)}>
                  All
                </button>
                <button type="button" className="chip chip--button" aria-pressed={onlyFlagged} onClick={() => setOnlyFlagged(true)}>
                  Needs review <span className="chip__count">{open.length}</span>
                </button>
              </div>
            </div>

            <div className="field-grid">
              {extraction.fields
                .filter((f) => !onlyFlagged || flagged(f.name))
                .map((f) => (
                  <FieldEditor
                    key={f.name}
                    evidence={f}
                    value={draft.fields[f.name]}
                    reasons={reasonsOf(f.name)}
                    selected={selected === f.name}
                    onSelect={() => setSelected(f.name)}
                    onChange={(value) => setField(f.name, value)}
                  />
                ))}
            </div>

            <div className="panel-head">
              <h2 className="section-title">Transactions</h2>
              <span className="meta" data-testid="balance-summary">
                {plural(liveRows.length, "row")} · {balanceSummary(check.data?.check)}
              </span>
            </div>

            {(draft.dayfirst !== null || check.data?.check.date_order_unclear) && (
              <div className="date-order" role="group" aria-labelledby="date-order-label">
                <span id="date-order-label">Dates such as 03/05 can be read two ways. They are printed:</span>
                {[true, false].map((dayfirst) => (
                  <button
                    key={String(dayfirst)}
                    type="button"
                    className="chip chip--button"
                    aria-pressed={draft.dayfirst === dayfirst}
                    onClick={() => update({ ...draft, dayfirst: draft.dayfirst === dayfirst ? null : dayfirst })}
                  >
                    {dayfirst ? "Day first (3 May)" : "Month first (March 5)"}
                  </button>
                ))}
              </div>
            )}

            <div className="cell-detail" aria-live="polite">
              {selected && selectedRow && !selectedRow.removed ? (
                <>
                  <span className="cell-detail__name">{nameOf(selected, draft)}</span>
                  <ConfidenceBadge evidence={selectedEvidence} />
                  <ReasonList reasons={reasonsOf(selected)} />
                  {selectedEvidence && !selectedEvidence.boxes.length && valueOf(selected) && (
                    <span className="meta">No location on the page</span>
                  )}
                  {selectedEvidence && isEdited(selected) && (
                    <ModelValue
                      value={selectedEvidence.value}
                      onRestore={() => setCell(selectedRow.key, selected.split(".")[1] as RowField, selectedEvidence.value)}
                    />
                  )}
                </>
              ) : (
                <span className="meta">Under each value: extraction confidence · OCR confidence. Select a cell to see why it is marked.</span>
              )}
            </div>

            <TransactionTable
              rows={draft.rows}
              isVisible={rowVisible}
              evidence={evidence}
              reasonsOf={reasonsOf}
              isEdited={isEdited}
              selected={selected}
              onSelect={setSelected}
              onChange={setCell}
              onToggleRemoved={toggleRemoved}
              onInsertBelow={insertBelow}
            />
            <div>
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => insertBelow(null)}>
                + Add a row
              </button>
            </div>
          </div>

          <footer className="extraction-panel__footer">
            {decide.isError && (
              <div role="alert" className="alert alert--error">
                Could not save: {decide.error instanceof ApiError ? decide.error.message : String(decide.error)}
              </div>
            )}
            {check.isError && (
              <div role="alert" className="alert alert--error">
                Could not check the values: {check.error instanceof ApiError ? check.error.message : String(check.error)}
                <span className="alert__actions">
                  <button type="button" onClick={() => void check.refetch()}>
                    Try again
                  </button>
                </span>
              </div>
            )}
            <p className="meta" role="status" data-testid="decision-hint">
              {!check.data || check.isError
                ? ""
                : blocking > 0
                  ? `Fix ${plural(blocking, "value")} with an invalid format before approving.`
                  : warnings > 0
                    ? `${plural(warnings, "check")} still ${warnings === 1 ? "fails" : "fail"}. Approve only if the page really says so.`
                    : "All checks on the values pass."}
            </p>
            <div className="extraction-panel__actions">
              <button type="button" className="btn btn--ghost" disabled={!changed || decide.isPending} onClick={reset}>
                Undo all changes
              </button>
              {task.can_discard && (
                <button type="button" className="btn btn--soft" disabled={decide.isPending} onClick={() => decide.mutate("discard")}>
                  Discard duplicate
                </button>
              )}
              <button
                type="button"
                className="btn btn--primary"
                disabled={!canApprove}
                aria-keyshortcuts="Control+Enter"
                title="Ctrl+Enter"
                onClick={() => decide.mutate("confirm")}
              >
                Approve & next
              </button>
            </div>
          </footer>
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

function PagerLink({ task, label, text }: { task: Parameters<typeof reviewPath>[0] | undefined; label: string; text: string }) {
  return task ? (
    <Link className="icon-button" to={reviewPath(task)} aria-label={label}>
      {text}
    </Link>
  ) : (
    <span className="icon-button" aria-hidden="true" data-disabled="true">
      {text}
    </span>
  );
}

function useDebounced<T>(value: T, delay: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

/** Focus a value in the form once React has rendered it (it may have been filtered out). */
function focusValue(id: ValueId): void {
  setTimeout(() => {
    const input = document.getElementById(`value-${id}`);
    input?.scrollIntoView({ block: "center", inline: "nearest" });
    input?.focus({ preventScroll: true });
  });
}

function nameOf(id: ValueId, draft: Draft): string {
  const [key, name] = id.split(".");
  if (!name) return FIELD_NAMES[key as StatementField];
  return `Row ${draft.rows.findIndex((r) => r.key === key) + 1} · ${COLUMN_NAMES[name as RowField]}`;
}

function balanceSummary(check: { issues: { path: string; code: string }[]; balances_checked: number } | undefined): string {
  if (!check) return "checking…";
  if (!check.balances_checked) return "running balance cannot be checked";
  const bad = check.issues.filter((i) => i.code === "balance_mismatch" && i.path !== "balance").length;
  return bad ? `running balance fails in ${plural(bad, "row")}` : "running balance matches";
}

function plural(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? "" : "s"}`;
}
