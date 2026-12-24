import { formatDateTime } from "../api/labels";
import type { DuplicateInfo } from "../api/types";

interface Props {
  filename: string;
  info: DuplicateInfo;
  onViewOriginal?: () => void;
  onDiscard?: () => void;
  onDismiss?: () => void;
}

// Feature F1: duplicate alert shown on upload, on the document row, and on the review page.
export default function DuplicateAlert({ filename, info, onViewOriginal, onDiscard, onDismiss }: Props) {
  const when = formatDateTime(info.matched_at);
  let message: string;
  if (info.kind === "file") {
    message = `"${filename}" was already uploaded on ${when} (batch ${info.matched_batch_id}). It was skipped, so no API cost was incurred.`;
  } else if (info.kind === "content_full") {
    message = `All ${info.overlap?.total ?? 0} transactions in this statement already exist for this account. Nothing new will be added.`;
  } else {
    message = `${info.overlap?.existing ?? 0} of ${info.overlap?.total ?? 0} transactions already exist. Only ${info.overlap?.new ?? 0} new rows will be added.`;
  }

  return (
    <div role="alert" className="alert alert--warning">
      <span>{message}</span>
      <span className="alert__actions">
        {onViewOriginal && <button onClick={onViewOriginal}>View original</button>}
        {info.kind === "content_full" && onDiscard && <button onClick={onDiscard}>Discard document</button>}
        {onDismiss && <button onClick={onDismiss}>Dismiss</button>}
      </span>
    </div>
  );
}
