// F5: how sure the two models were about a value: Information Extract (high / low) and OCR.
import { percent } from "../api/labels";
import type { ExtractedValue } from "../api/types";

const ocrIsLow = (evidence: ExtractedValue) => evidence.flags.some((f) => f.code === "ocr_low_confidence");

/** The same two values in one small line, for a table cell. Nothing for an empty cell. */
export function CellConfidence({ id, evidence }: { id: string; evidence: ExtractedValue | undefined }) {
  if (!evidence?.value) return null;
  const { ie_confidence: ie, ocr_confidence: ocr } = evidence;
  return (
    <span id={id} className="cell-confidence">
      {ie && (
        <span className={ie === "low" ? "is-low" : undefined}>
          <span className="visually-hidden">Extraction confidence </span>
          {ie === "low" ? "Low" : "High"}
        </span>
      )}
      {ie && ocr != null && " · "}
      {ocr != null && (
        <span className={ocrIsLow(evidence) ? "is-low" : undefined}>
          <span className="visually-hidden">OCR confidence </span>
          {percent(ocr)}
        </span>
      )}
    </span>
  );
}

/** Instead of the confidences, which are about the model's value, not the one a person typed. */
export function EditedNote({ id, name, onRestore }: { id?: string; name: string; onRestore: () => void }) {
  return (
    <span id={id} className="edited-note">
      Edited ·{" "}
      <button type="button" className="link-button" title="Bring back the model's value" onClick={onRestore}>
        Restore<span className="visually-hidden"> {name}</span>
      </button>
    </span>
  );
}

export default function ConfidenceBadge({ evidence }: { evidence: ExtractedValue | undefined }) {
  if (!evidence) return <span className="meta">Added by you</span>;
  const low = ocrIsLow(evidence);
  return (
    <span className="chips chips--tight">
      {evidence.ie_confidence && (
        <span className={`badge badge--sm tone--${evidence.ie_confidence === "low" ? "warning" : "success"}`}>
          Extraction {evidence.ie_confidence}
        </span>
      )}
      {evidence.ocr_confidence != null && (
        <span className={`badge badge--sm tone--${low ? "warning" : "success"}`}>
          OCR {percent(evidence.ocr_confidence)}
        </span>
      )}
    </span>
  );
}
