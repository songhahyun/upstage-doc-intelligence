"""Routes for F5: review queue, task detail, and resolving either kind of review."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from docflow.api.deps import AppPipeline, Blobs, DbSession
from docflow.api.routes.documents import document_out
from docflow.api.schemas import (
    ClassificationDecision,
    ClassificationDecisionResult,
    DiscardExtraction,
    ExtractedRowOut,
    ExtractedValueOut,
    ExtractionCheckOut,
    ExtractionDecision,
    ExtractionDecisionResult,
    ExtractionOut,
    InvalidExtraction,
    ReviewStatusName,
    ReviewTaskDetail,
    ReviewTaskOut,
    ReviewTypeName,
    ValueIssue,
)
from docflow.domain.enums import ReviewStatus, ReviewType
from docflow.domain.extraction import ROW_FIELDS, STATEMENT_FIELDS, ExtractionResult
from docflow.pipeline.orchestrator import Conflict, NotFound
from docflow.pipeline.states import DocumentStatus as S
from docflow.pipeline.steps import review as review_step
from docflow.storage.models import ExtractedField, ReviewTask
from docflow.storage.repositories import extracted_fields_repo, review_repo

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


@router.get("/review/tasks/{task_id}", response_model=ReviewTaskDetail)
def get_review_task(
    task_id: str, session: DbSession, blobs: Blobs, response: Response
) -> ReviewTaskDetail:
    task = _get_task(session, task_id)
    detail = ReviewTaskDetail(**task_out(session, task).model_dump())
    if task.type == ReviewType.EXTRACTION and task.status == ReviewStatus.PENDING:
        detail.can_discard = review_step.can_discard(task.document)
        extracted = review_step.load_extraction(task.document, blobs)
        if extracted is not None:
            stored = extracted_fields_repo.list_for_document(session, task.document_id)
            detail.extraction = extraction_out(extracted, stored)
            response.headers["Cache-Control"] = "no-store"  # unmasked personal data
    return detail


def extraction_out(extracted: ExtractionResult, stored: list[ExtractedField]) -> ExtractionOut:
    """Unmasked values from the blob store, joined with the evidence in the database."""
    evidence = {(f.row_index, f.field_name): f for f in stored}

    def value_out(name: str, row_index: int | None, value: str) -> ExtractedValueOut:
        found = evidence.get((row_index, name))
        location = (found.bbox_json if found else None) or {}
        return ExtractedValueOut(
            name=name,
            value=value,
            ie_confidence=found.ie_confidence if found else None,
            ocr_confidence=found.ocr_confidence if found else None,
            page=location.get("page"),
            boxes=location.get("boxes", []),
            flags=found.validation_flags_json if found else [],
        )

    return ExtractionOut(
        fields=[value_out(name, None, extracted.fields[name]) for name in STATEMENT_FIELDS],
        rows=[
            ExtractedRowOut(
                index=i,
                date_carried=bool(row.get("date_carried")),
                cells=[value_out(n, i, review_step.printed_cell(row, n)) for n in ROW_FIELDS],
            )
            for i, row in enumerate(extracted.rows)
        ],
    )


def check_out(review: review_step.Review) -> ExtractionCheckOut:
    return ExtractionCheckOut(
        issues=[
            ValueIssue(
                path=path, code=f.code, detail=f.detail, blocking=f.code in review_step.BLOCKING
            )
            for path, flags in review.check.flags.items()
            for f in flags
        ],
        balances_checked=review.check.balances_checked,
        date_order_unclear=review.check.date_order_unclear,
    )


@router.post(
    "/review/tasks/{task_id}/extraction",
    response_model=ExtractionDecisionResult,
    responses={422: {"model": InvalidExtraction}},
)
def resolve_extraction(
    task_id: str, decision: ExtractionDecision, session: DbSession, pipeline: AppPipeline
) -> ExtractionDecisionResult | JSONResponse:
    """Check, confirm or discard. Values that fail format validation cannot be confirmed."""
    try:
        if isinstance(decision, DiscardExtraction):
            pipeline.discard_extraction(session, task_id)
            return ExtractionDecisionResult(document_status=S.DISCARDED_DUPLICATE, check=None)
        values = review_step.SubmittedValues(
            fields=decision.values.fields.model_dump(),
            rows=[row.model_dump() for row in decision.values.rows],
            dayfirst=decision.values.dayfirst,
        )
        if decision.action == "check":
            check = check_out(pipeline.check_extraction(session, task_id, values))
            return ExtractionDecisionResult(document_status=S.EXTRACTION_REVIEW, check=check)
        review = pipeline.confirm_extraction(session, task_id, values)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Conflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except review_step.InvalidRows as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if review.blocked:
        body = InvalidExtraction(
            message="Some values are not in a valid format.", check=check_out(review)
        )
        return JSONResponse(status_code=422, content=body.model_dump(mode="json"))
    return ExtractionDecisionResult(document_status=S.CONFIRMED, check=check_out(review))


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
