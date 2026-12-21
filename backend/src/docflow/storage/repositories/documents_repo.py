"""Repository: documents.

Feature: F1 (file-hash lookup, cost saved); F5/F7 add more queries.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docflow.pipeline.states import DocumentStatus as S
from docflow.storage.models import ApiCall, Document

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
