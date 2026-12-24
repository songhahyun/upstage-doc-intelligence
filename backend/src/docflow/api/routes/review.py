"""Routes for F5: review queue, task detail, and resolving classification review.

POST /review/tasks/{id}/extraction arrives with extraction review (M4).
"""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, HTTPException
from sqlalchemy.orm import Session

from docflow.api.deps import AppPipeline, DbSession
from docflow.api.routes.documents import document_out
from docflow.api.schemas import (
    ClassificationDecision,
    ClassificationDecisionResult,
    ReviewStatusName,
    ReviewTaskOut,
    ReviewTypeName,
)
from docflow.pipeline.orchestrator import Conflict, NotFound
from docflow.pipeline.states import DocumentStatus as S
from docflow.storage.models import ReviewTask
from docflow.storage.repositories import review_repo

router = APIRouter(tags=["review"])


def task_out(session: Session, task: ReviewTask) -> ReviewTaskOut:
    return ReviewTaskOut(
        id=task.id,
        type=task.type,
        status=task.status,
        reasons=list(task.reasons_json or []),
        created_at=task.created_at,
        resolved_at=task.resolved_at,
        document=document_out(session, task.document),
    )


def _get_task(session: Session, task_id: str) -> ReviewTask:
    task = session.get(ReviewTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Review task not found.")
    return task


@router.get("/review/tasks", response_model=list[ReviewTaskOut])
def list_review_tasks(
    session: DbSession,
    type: ReviewTypeName | None = None,
    status: ReviewStatusName | None = None,
    batch_id: str | None = None,
) -> list[ReviewTaskOut]:
    tasks = review_repo.list_tasks(session, review_type=type, status=status, batch_id=batch_id)
    return [task_out(session, t) for t in tasks]


@router.get("/review/tasks/{task_id}", response_model=ReviewTaskOut)
def get_review_task(task_id: str, session: DbSession) -> ReviewTaskOut:
    return task_out(session, _get_task(session, task_id))


@router.post(
    "/review/tasks/{task_id}/classification", response_model=ClassificationDecisionResult
)
def resolve_classification(
    task_id: str,
    decision: ClassificationDecision,
    session: DbSession,
    pipeline: AppPipeline,
    background: BackgroundTasks,
) -> ClassificationDecisionResult:
    """Set the final label. `bank_statement` continues to extraction; others end unsupported."""
    try:
        status = pipeline.resolve_classification(session, task_id, decision.label)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Conflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    task = _get_task(session, task_id)
    session.refresh(task)
    session.refresh(task.document)
    if status == S.EXTRACTING:
        background.add_task(pipeline.start_extraction, task.document_id)
    return ClassificationDecisionResult(task=task_out(session, task), document_status=status)
