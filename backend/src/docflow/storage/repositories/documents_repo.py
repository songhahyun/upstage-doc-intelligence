"""Repository: documents.

Feature: F1 (file-hash lookup, cost saved); F2 (claiming a document for a stage);
F5/F7 add more queries.
"""
from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from docflow.pipeline.states import DocumentStatus as S
from docflow.pipeline.states import check_transition
from docflow.storage.models import ApiCall, Document, utcnow

# A document in one of these states is not an "original" a new upload can match:
# FAILED may be reprocessed, and duplicates point at their own original.
NOT_AN_ORIGINAL = (S.FAILED, S.DUPLICATE_FILE, S.DISCARDED_DUPLICATE)


def find_original_by_hash(session: Session, file_sha256: str) -> Document | None:
    """The earliest document with these bytes that a new upload should be matched to."""
    stmt = (
        select(Document)
        .where(Document.file_sha256 == file_sha256)
        .where(Document.status.not_in([s.value for s in NOT_AN_ORIGINAL]))
        .order_by(Document.created_at, Document.id)
        .limit(1)
    )
    return session.scalars(stmt).first()


def recorded_cost_usd(session: Session, document_id: str) -> float:
    """Sum of estimated cost over all API call attempts recorded for a document."""
    stmt = select(func.coalesce(func.sum(ApiCall.est_cost_usd), 0.0)).where(
        ApiCall.document_id == document_id
    )
    return float(session.scalar(stmt) or 0.0)


def claim(session: Session, document_id: str, current: S, target: S) -> bool:
    """Move a document from `current` to `target` only if it is still in `current`.

    A conditional UPDATE, so a document is picked up by one worker only. Commit afterwards.
    """
    check_transition(current, target)
    result = session.execute(
        update(Document)
        .where(Document.id == document_id, Document.status == current)
        .values(status=target, updated_at=utcnow())
    )
    return result.rowcount == 1
