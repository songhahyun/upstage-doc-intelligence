"""API request/response models. Mirrored in frontend/src/api/types.ts."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DuplicateKind = Literal["file", "content_full", "content_partial"]


class OverlapInfo(BaseModel):
    total: int
    existing: int
    new: int


class DuplicateInfo(BaseModel):
    kind: DuplicateKind
    matched_document_id: str
    matched_batch_id: str
    matched_filename: str
    matched_at: datetime
    overlap: OverlapInfo | None = None
    cost_saved_usd: float | None = None


class UploadedDocument(BaseModel):
    id: str
    filename: str
    status: str
    duplicate: DuplicateInfo | None = None


class UploadResponse(BaseModel):
    batch_id: str
    documents: list[UploadedDocument]


class FileErrorOut(BaseModel):
    filename: str
    code: str
    message: str


class UploadErrorResponse(BaseModel):
    """Body of a rejected upload (HTTP 422); nothing from the request was stored."""

    message: str
    errors: list[FileErrorOut]


class BatchCreate(BaseModel):
    name: str | None = Field(default=None, max_length=200)


class BatchOut(BaseModel):
    id: str
    name: str | None
    created_at: datetime


class ClassificationOut(BaseModel):
    """F2 result. `label_final` is null while the document waits for review."""

    label_model: str | None
    confidence: float | None
    label_final: str | None
    label_source: str | None


class DocumentOut(BaseModel):
    id: str
    batch_id: str
    filename: str
    status: str
    created_at: datetime
    has_image: bool
    duplicate: DuplicateInfo | None = None
    classification: ClassificationOut | None = None
    failed_stage: str | None = None
    error_code: str | None = None
    pending_review_task_id: str | None = None


class BatchDetail(BatchOut):
    status_counts: dict[str, int]
    documents: list[DocumentOut]


# --- review (F5) -------------------------------------------------------------

ReviewTypeName = Literal["classification", "extraction"]
ReviewStatusName = Literal["pending", "resolved", "discarded"]
# The four labels plus `others` ("none of these"), which ends in DONE_UNSUPPORTED.
ClassificationLabel = Literal["invoice", "receipt", "passport", "bank_statement", "others"]


class ReviewTaskOut(BaseModel):
    id: str
    type: ReviewTypeName
    status: ReviewStatusName
    reasons: list[str]
    created_at: datetime
    resolved_at: datetime | None
    document: DocumentOut


class ClassificationDecision(BaseModel):
    label: ClassificationLabel


class ClassificationDecisionResult(BaseModel):
    task: ReviewTaskOut
    document_status: str


class RetryResult(BaseModel):
    document_id: str
    status: str
