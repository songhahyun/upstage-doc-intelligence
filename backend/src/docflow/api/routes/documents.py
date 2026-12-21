"""Routes for F1: document detail (incl. duplicate info) and image.

POST /documents/{id}/retry arrives with the pipeline (M2).
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy.orm import Session

from docflow.api.deps import Blobs, DbSession
from docflow.api.schemas import DocumentOut
from docflow.pipeline.steps.dedupe import duplicate_info
from docflow.storage.models import Document, utcnow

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
