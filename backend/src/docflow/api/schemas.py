"""API request/response models.

The `DuplicateInfo` shape is mirrored in frontend/src/api/types.ts (feature F1).
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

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
