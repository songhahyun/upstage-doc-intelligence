// F5: edit one statement field, with its confidence, the model's value and the open reasons.
import { FIELD_NAMES, reasonText, reasonTone } from "../api/labels";
import type { ExtractedValue, StatementField, ValueFlag } from "../api/types";
import ConfidenceBadge, { EditedNote } from "./ConfidenceBadge";

interface Props {
  evidence: ExtractedValue<StatementField>;
  value: string;
  reasons: ValueFlag[];
  selected: boolean;
  onSelect: () => void;
  onChange: (value: string) => void;
}

export default function FieldEditor({ evidence, value, reasons, selected, onSelect, onChange }: Props) {
  const id = `value-${evidence.name}`;
  const edited = value.trim() !== evidence.value.trim();
  const tone = reasonTone(reasons.map((r) => r.code)) ?? (edited ? "edited" : null);
  return (
    <div className={`field-editor${tone ? ` mark--${tone}` : ""}`} data-selected={selected}>
      <div className="field-editor__head">
        <label htmlFor={id} className="field__label">
          {FIELD_NAMES[evidence.name]}
        </label>
        {edited ? (
          <EditedNote
            name={FIELD_NAMES[evidence.name]}
            onRestore={() => {
              onChange(evidence.value);
              document.getElementById(id)?.focus(); // the button disappears
            }}
          />
        ) : (
          <ConfidenceBadge evidence={evidence} />
        )}
      </div>
      <input
        id={id}
        className="input"
        value={value}
        maxLength={1000}
        autoComplete="off"
        spellCheck={false}
        aria-invalid={tone === "invalid"}
        aria-describedby={`${id}-notes`}
        onFocus={onSelect}
        onChange={(e) => onChange(e.target.value)}
      />
      <div id={`${id}-notes`} className="field-editor__notes">
        <ReasonList reasons={reasons} />
        {edited && <ModelValue value={evidence.value} />}
      </div>
    </div>
  );
}

/** The reason in one line, for a tooltip. */
export function reasonLine(reason: ValueFlag): string {
  const detail = extraDetail(reason);
  return reasonText(reason.code) + (detail ? ` (${detail})` : "");
}

/** The detail, unless it only repeats the reason. */
function extraDetail({ code, detail }: ValueFlag): string | null {
  return reasonTone([code]) === "unsure" || reasonText(code).toLowerCase() === detail.toLowerCase() ? null : detail;
}

export function ReasonList({ reasons }: { reasons: ValueFlag[] }) {
  return (
    <>
      {reasons.map((r) => (
        <span key={r.code} className={`reason reason--${reasonTone([r.code])}`}>
          {reasonText(r.code)}
          {extraDetail(r) && <span className="reason__detail"> ({extraDetail(r)})</span>}
        </span>
      ))}
    </>
  );
}

export function ModelValue({ value }: { value: string }) {
  return (
    <span className="meta">
      Model read: <strong>{value || "nothing"}</strong>
    </span>
  );
}
