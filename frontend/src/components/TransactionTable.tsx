// F5: editable transaction table. Each cell that needs a look is marked on its own. The
// details of the selected cell are shown above the table, where there is room for them.
import { COLUMN_NAMES, reasonTone } from "../api/labels";
import type { ExtractedValue, RowField, ValueFlag } from "../api/types";
import { CellConfidence } from "./ConfidenceBadge";
import { reasonLine } from "./FieldEditor";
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
          {rows.map((row, i) => isVisible(row) && <Row key={row.key} {...props} row={row} index={i} />)}
        </tbody>
      </table>
    </div>
  );
}

function Row({ row, index, ...p }: Props & { row: DraftRow; index: number }) {
  const number = index + 1;
  return (
    <tr className={row.removed ? "is-removed" : undefined}>
      <th scope="row">{number}</th>
      {ROW_FIELDS.map((name) => {
        const id = cellId(row, name);
        const reasons = row.removed ? [] : p.reasonsOf(id);
        const tone = reasonTone(reasons.map((r) => r.code));
        const common = {
          id: `value-${id}`,
          className: "cell-input",
          value: row.cells[name],
          disabled: row.removed,
          "aria-label": `Row ${number}, ${COLUMN_NAMES[name]}`,
          "aria-invalid": tone === "invalid",
          title: reasons.map(reasonLine).join(", ") || undefined,
          "aria-describedby": `confidence-${id}`,
          onFocus: () => p.onSelect(id),
        };
        return (
          <td
            key={name}
            className={`col-${name}${tone ? ` mark--${tone}` : ""}`}
            data-selected={p.selected === id}
            data-edited={p.isEdited(id)}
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
            {!row.removed && <CellConfidence id={`confidence-${id}`} evidence={p.evidence.get(id)} />}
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
