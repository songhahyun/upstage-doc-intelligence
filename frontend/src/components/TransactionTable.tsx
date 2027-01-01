// F5: editable transaction table. Each cell that needs a look is marked on its own; selecting
// it opens a box next to the cell with the reasons and the model's value.
import { useState } from "react";

import { COLUMN_NAMES, reasonTone } from "../api/labels";
import type { ExtractedValue, RowField, ValueFlag } from "../api/types";
import CellPopover from "./CellPopover";
import { CellConfidence, EditedNote } from "./ConfidenceBadge";
import { ModelValue, ReasonList, reasonLine } from "./FieldEditor";
import { carriedDate, cellId, ROW_FIELDS, type DraftRow, type ValueId } from "../review/draft";

const ROW_TYPE_NAMES: Record<string, string> = {
  opening: "Opening",
  transaction: "Transaction",
  closing: "Closing",
};

interface Props {
  rows: DraftRow[]; // every row, so row numbers and carried dates stay right when filtered
  isVisible: (row: DraftRow) => boolean;
  evidence: Map<ValueId, ExtractedValue>;
  reasonsOf: (id: ValueId) => ValueFlag[];
  isEdited: (id: ValueId) => boolean;
  selected: ValueId | null;
  onSelect: (id: ValueId) => void;
  onChange: (key: string, name: RowField, value: string) => void;
  onToggleRemoved: (key: string) => void;
  onInsertBelow: (key: string) => void;
}

export default function TransactionTable(props: Props) {
  const { rows, isVisible } = props;
  const [open, setOpen] = useState<ValueId | null>(null); // the cell whose box is shown
  return (
    <div className="table-scroll">
      <table className="edit-table">
        <thead>
          <tr>
            <th scope="col">#</th>
            {ROW_FIELDS.map((name) => (
              <th key={name} scope="col" className={`col-${name}`}>
                {COLUMN_NAMES[name]}
              </th>
            ))}
            <th scope="col">
              <span className="visually-hidden">Row actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => isVisible(row) && <Row key={row.key} {...props} row={row} index={i} open={open} setOpen={setOpen} />)}
        </tbody>
      </table>
    </div>
  );
}

interface RowProps extends Props {
  row: DraftRow;
  index: number;
  open: ValueId | null;
  setOpen: (id: ValueId | null) => void;
}

function Row({ row, index, ...p }: RowProps) {
  const number = index + 1;
  return (
    <tr className={row.removed ? "is-removed" : undefined}>
      <th scope="row">{number}</th>
      {ROW_FIELDS.map((name) => {
        const id = cellId(row, name);
        const reasons = row.removed ? [] : p.reasonsOf(id);
        const evidence = p.evidence.get(id);
        const edited = p.isEdited(id);
        // A problem that remains after the edit keeps its color.
        const tone = reasonTone(reasons.map((r) => r.code)) ?? (edited && !row.removed ? "edited" : null);
        const explained = p.open === id && !row.removed && (reasons.length > 0 || (edited && evidence !== undefined));
        const common = {
          id: `value-${id}`,
          className: "cell-input",
          value: row.cells[name],
          disabled: row.removed,
          "aria-label": `Row ${number}, ${COLUMN_NAMES[name]}`,
          "aria-invalid": tone === "invalid",
          title: explained ? undefined : reasons.map(reasonLine).join(", ") || undefined,
          "aria-describedby": `confidence-${id}${explained ? ` why-${id}` : ""}`,
          onFocus: () => {
            p.onSelect(id);
            p.setOpen(id);
          },
          onClick: () => p.setOpen(id), // again after Escape
        };
        return (
          <td
            key={name}
            className={`col-${name}${tone ? ` mark--${tone}` : ""}`}
            data-selected={p.selected === id}
            data-edited={edited}
            onBlur={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget)) p.setOpen(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") p.setOpen(null);
            }}
          >
            {name === "row_type" ? (
              <select {...common} onChange={(e) => p.onChange(row.key, name, e.target.value)}>
                {Object.entries(ROW_TYPE_NAMES).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            ) : (
              <input
                {...common}
                maxLength={1000}
                autoComplete="off"
                spellCheck={false}
                placeholder={name === "date" ? carriedDate(p.rows, index) : undefined}
                onChange={(e) => p.onChange(row.key, name, e.target.value)}
              />
            )}
            {!row.removed &&
              (evidence && edited ? (
                <EditedNote
                  id={`confidence-${id}`}
                  name={`row ${number}, ${COLUMN_NAMES[name]}`}
                  onRestore={() => {
                    p.onChange(row.key, name, evidence.value);
                    document.getElementById(`value-${id}`)?.focus(); // the button disappears
                  }}
                />
              ) : (
                <CellConfidence id={`confidence-${id}`} evidence={evidence} />
              ))}
            {explained && (
              <CellPopover id={`why-${id}`} anchorId={`value-${id}`} preferAbove={name === "row_type"}>
                <span className="cell-popover__name">
                  Row {number} · {COLUMN_NAMES[name]}
                </span>
                <ReasonList reasons={reasons} />
                {evidence && !evidence.boxes.length && evidence.value && name !== "row_type" && (
                  <span className="meta">No location on the page</span>
                )}
                {evidence && edited && <ModelValue value={evidence.value} />}
              </CellPopover>
            )}
          </td>
        );
      })}
      <td className="col-actions">
        {row.removed ? (
          <button type="button" className="btn btn--soft btn--sm" onClick={() => p.onToggleRemoved(row.key)}>
            Restore<span className="visually-hidden"> row {number}</span>
          </button>
        ) : (
          <>
            <button
              type="button"
              className="icon-button"
              aria-label={`Insert a row below row ${number}`}
              title="Insert a row below"
              onClick={() => p.onInsertBelow(row.key)}
            >
              +
            </button>
            <button
              type="button"
              className="icon-button"
              aria-label={`Remove row ${number}`}
              title="Remove this row"
              onClick={() => p.onToggleRemoved(row.key)}
            >
              ✕
            </button>
          </>
        )}
      </td>
    </tr>
  );
}
