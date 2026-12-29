"""Write one api_calls row per external call attempt.

Feature: F8 (see docs/design.md)

Cost columns (`est_cost_usd`, `est_cost_usd_max`, `pricing_version`) are filled in M6;
until then they stay null and cost totals read as 0.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from docflow.clients.base import CallAttempt
from docflow.storage.models import ApiCall


def record_attempt(
    session: Session, attempt: CallAttempt, *, document_id: str | None, batch_id: str | None
) -> ApiCall:
    row = ApiCall(
        document_id=document_id,
        batch_id=batch_id,
        provider=attempt.provider,
        endpoint=attempt.endpoint,
        mode=attempt.mode,
        attempt=attempt.attempt,
        status=attempt.status,
        http_status=attempt.http_status,
        latency_ms=attempt.latency_ms,
        pages_billed=attempt.pages_billed,
        input_tokens=attempt.input_tokens,
        output_tokens=attempt.output_tokens,
    )
    session.add(row)
    return row
