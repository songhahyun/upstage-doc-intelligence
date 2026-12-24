"""Repository: review tasks (F5)."""
from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from docflow.domain.enums import ReviewStatus, ReviewType
from docflow.storage.models import Document, ReviewTask, utcnow


def create_task(
    session: Session, document_id: str, review_type: ReviewType, reasons: list[str]
) -> ReviewTask:
    task = ReviewTask(
        document_id=document_id,
        type=review_type,
        status=ReviewStatus.PENDING,
        reasons_json=list(reasons),
    )
    session.add(task)
    return task


def list_tasks(
    session: Session,
    *,
    review_type: str | None = None,
    status: str | None = None,
    batch_id: str | None = None,
) -> list[ReviewTask]:
    stmt = select(ReviewTask).join(Document).order_by(ReviewTask.created_at, ReviewTask.id)
    if review_type:
        stmt = stmt.where(ReviewTask.type == review_type)
    if status:
        stmt = stmt.where(ReviewTask.status == status)
    if batch_id:
        stmt = stmt.where(Document.batch_id == batch_id)
    return list(session.scalars(stmt))


def pending_task_for(session: Session, document_id: str) -> ReviewTask | None:
    stmt = select(ReviewTask).where(
        ReviewTask.document_id == document_id, ReviewTask.status == ReviewStatus.PENDING
    )
    return session.scalars(stmt.order_by(ReviewTask.created_at)).first()


def close_pending(session: Session, task_id: str, status: ReviewStatus) -> bool:
    """Close the task if it is still pending. False if someone else closed it first.

    A conditional UPDATE, so two concurrent submissions cannot both succeed.
    """
    result = session.execute(
        update(ReviewTask)
        .where(ReviewTask.id == task_id, ReviewTask.status == ReviewStatus.PENDING)
        .values(status=status, resolved_at=utcnow())
    )
    return result.rowcount == 1
