"""Routes for documents: detail (duplicate info F1, classification F2), image, retry."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response
from sqlalchemy.orm import Session

from docflow.api.deps import AppPipeline, Blobs, DbSession
from docflow.api.schemas import ClassificationOut, DocumentOut, RetryResult
from docflow.pipeline.orchestrator import Conflict, NotFound
from docflow.pipeline.steps.dedupe import duplicate_info
from docflow.storage.models import Document, utcnow
from docflow.storage.repositories import review_repo

router = APIRouter(tags=["documents"])

MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg"}


def image_available(doc: Document) -> bool:
    return (
        doc.blob_path is not None
        and doc.blob_expires_at is not None
        and doc.blob_expires_at > utcnow()
    )


def document_out(session: Session, doc: Document) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        batch_id=doc.batch_id,
        filename=doc.filename,
        status=doc.status,
        created_at=doc.created_at,
        has_image=image_available(doc),
        duplicate=duplicate_info(session, doc),
        classification=classification_out(doc),
        failed_stage=doc.failed_stage,
        error_code=doc.error_code,
        pending_review_task_id=getattr(review_repo.pending_task_for(session, doc.id), "id", None),
    )


def classification_out(doc: Document) -> ClassificationOut | None:
    if doc.cls_label_model is None and doc.cls_label_final is None:
        return None
    return ClassificationOut(
        label_model=doc.cls_label_model,
        confidence=doc.cls_confidence,
        label_final=doc.cls_label_final,
        label_source=doc.cls_label_source,
    )


def _get_document(session: Session, document_id: str) -> Document:
    doc = session.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return doc


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, session: DbSession) -> DocumentOut:
    return document_out(session, _get_document(session, document_id))


@router.get(
    "/documents/{document_id}/image",
    response_class=Response,
    responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}},
)
def get_document_image(
    document_id: str,
    session: DbSession,
    blobs: Blobs,
) -> Response:
    doc = _get_document(session, document_id)
    data = blobs.get(doc.blob_path) if image_available(doc) else None
    if data is None:
        # Duplicates never store an image; others expire after BLOB_TTL_HOURS.
        raise HTTPException(status_code=404, detail="Image is not available.")
    ext = doc.blob_path.rsplit(".", 1)[-1]
    return Response(content=data, media_type=MEDIA_TYPES.get(ext, "application/octet-stream"))


@router.post("/documents/{document_id}/retry", response_model=RetryResult, status_code=202)
def retry_document(
    document_id: str,
    session: DbSession,
    pipeline: AppPipeline,
    background: BackgroundTasks,
) -> RetryResult:
    """Resume a FAILED document at the stage that failed (runs in the background)."""
    try:
        status = pipeline.retry(session, document_id)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Conflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    background.add_task(pipeline.resume, document_id, status)
    return RetryResult(document_id=document_id, status=status)
