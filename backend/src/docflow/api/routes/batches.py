"""Routes for F1: create a batch with its files, add files, batch status.

A batch is only created together with accepted files, so no batch is left empty.

After an upload, new originals are classified in the background (F2); file duplicates
never reach the pipeline, so they cost no API call.
"""
from __future__ import annotations

from collections import Counter
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from docflow.api.deps import AppPipeline, AppSettings, Blobs, DbSession
from docflow.api.routes.documents import document_out
from docflow.api.schemas import (
    BatchDetail,
    FileErrorOut,
    UploadedDocument,
    UploadErrorResponse,
    UploadResponse,
)
from docflow.pipeline.intake import (
    IncomingFile,
    UploadRejected,
    clean_filename,
    ingest_files,
    ingest_new_batch,
)
from docflow.pipeline.orchestrator import Pipeline
from docflow.pipeline.states import DocumentStatus as S
from docflow.pipeline.steps.dedupe import duplicate_info
from docflow.storage.models import Batch, Document

router = APIRouter(tags=["batches"])


def _get_batch(session: Session, batch_id: str) -> Batch:
    batch = session.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found.")
    return batch


def _read_files(files: list[UploadFile], limit: int) -> list[IncomingFile]:
    incoming = []
    for upload in files:
        data = upload.file.read(limit + 1)  # stop reading past the limit
        incoming.append(
            IncomingFile(clean_filename(upload.filename), data[:limit], len(data) > limit)
        )
    return incoming


def _rejected(exc: UploadRejected) -> JSONResponse:
    body = UploadErrorResponse(
        message=exc.message,
        errors=[FileErrorOut(**vars(e)) for e in exc.errors],
    )
    return JSONResponse(status_code=422, content=body.model_dump())


def _uploaded(
    session: Session,
    batch: Batch,
    documents: list[Document],
    pipeline: Pipeline,
    background: BackgroundTasks,
) -> UploadResponse:
    new_ids = [d.id for d in documents if d.status == S.UPLOADED]
    if new_ids:
        background.add_task(pipeline.process_documents, new_ids)
    return UploadResponse(
        batch_id=batch.id,
        documents=[
            UploadedDocument(
                id=d.id,
                filename=d.filename,
                status=d.status,
                duplicate=duplicate_info(session, d),
            )
            for d in documents
        ],
    )


@router.post(
    "/batches",
    response_model=UploadResponse,
    status_code=201,
    responses={422: {"model": UploadErrorResponse}},
)
def create_batch(
    files: Annotated[list[UploadFile], File()],
    session: DbSession,
    blobs: Blobs,
    settings: AppSettings,
    pipeline: AppPipeline,
    background: BackgroundTasks,
    name: Annotated[str | None, Form(max_length=200)] = None,
) -> UploadResponse | JSONResponse:
    """Create a batch with its first files. A rejected upload creates no batch."""
    try:
        batch, documents = ingest_new_batch(
            session,
            blobs,
            (name or "").strip() or None,
            _read_files(files, settings.max_upload_bytes),
            max_bytes=settings.max_upload_bytes,
            max_files_per_batch=settings.max_files_per_batch,
        )
    except UploadRejected as exc:
        return _rejected(exc)
    return _uploaded(session, batch, documents, pipeline, background)


@router.post(
    "/batches/{batch_id}/documents",
    response_model=UploadResponse,
    status_code=201,
    responses={422: {"model": UploadErrorResponse}},
)
def upload_documents(
    batch_id: str,
    files: Annotated[list[UploadFile], File()],
    session: DbSession,
    blobs: Blobs,
    settings: AppSettings,
    pipeline: AppPipeline,
    background: BackgroundTasks,
) -> UploadResponse | JSONResponse:
    """Add files to an existing batch."""
    batch = _get_batch(session, batch_id)
    try:
        documents = ingest_files(
            session,
            blobs,
            batch,
            _read_files(files, settings.max_upload_bytes),
            max_bytes=settings.max_upload_bytes,
            max_files_per_batch=settings.max_files_per_batch,
        )
    except UploadRejected as exc:
        return _rejected(exc)
    return _uploaded(session, batch, documents, pipeline, background)


@router.get("/batches/{batch_id}", response_model=BatchDetail)
def get_batch(batch_id: str, session: DbSession) -> BatchDetail:
    batch = _get_batch(session, batch_id)
    return BatchDetail(
        id=batch.id,
        name=batch.name,
        created_at=batch.created_at,
        status_counts=dict(Counter(d.status for d in batch.documents)),
        documents=[document_out(session, d) for d in batch.documents],
    )
