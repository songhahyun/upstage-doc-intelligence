"""API request/response models.

The `DuplicateInfo` shape is mirrored in frontend/src/api/types.ts (feature F1).
"""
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


class DocumentOut(BaseModel):
    id: str
    batch_id: str
    filename: str
    status: str
    created_at: datetime
    has_image: bool
    duplicate: DuplicateInfo | None = None


class BatchDetail(BatchOut):
    status_counts: dict[str, int]
    documents: list[DocumentOut]
