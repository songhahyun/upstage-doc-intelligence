// F5: how sure the two models were about a value: Information Extract (high / low) and OCR.
import { percent } from "../api/labels";
import type { ExtractedValue } from "../api/types";

export default function ConfidenceBadge({ evidence }: { evidence: ExtractedValue | undefined }) {
  if (!evidence) return <span className="meta">Added by you</span>;
  const low = evidence.flags.some((f) => f.code === "ocr_low_confidence");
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
