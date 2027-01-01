"""SQLAlchemy models (docs/design.md, section 3).

M1 defines `batches`, `documents` and `api_calls`; M2 adds `review_tasks`; M3
adds `extracted_fields`. The remaining tables (accounts, transactions, processing_events) are
added with the milestones that use them. Keep docs/database.md in step with this file.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from docflow.domain.enums import ReviewStatus
from docflow.pipeline.states import WAITING_FOR_REVIEW, DocumentStatus
from docflow.storage.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


class UTCDateTime(TypeDecorator):
    """Stores UTC; always returns timezone-aware values (SQLite drops the offset)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime; use timezone-aware UTC values")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Batch(Base):
    __tablename__ = "batches"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("b"))
    name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    documents: Mapped[list[Document]] = relationship(
        back_populates="batch", order_by="Document.created_at"
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("d"))
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    file_sha256: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(32), default=DocumentStatus.UPLOADED)
    failed_stage: Mapped[str | None] = mapped_column(String(32))

    cls_label_model: Mapped[str | None] = mapped_column(String(32))
    cls_confidence: Mapped[float | None] = mapped_column(Float)
    cls_label_final: Mapped[str | None] = mapped_column(String(32))
    cls_label_source: Mapped[str | None] = mapped_column(String(16))

    account_id: Mapped[int | None] = mapped_column(Integer)  # FK to accounts added in M5
    duplicate_kind: Mapped[str | None] = mapped_column(String(16))
    duplicate_of_document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id"))
    rows_inserted: Mapped[int | None] = mapped_column(Integer)
    rows_skipped_duplicate: Mapped[int | None] = mapped_column(Integer)

    blob_path: Mapped[str | None] = mapped_column(String(500))
    blob_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    batch: Mapped[Batch] = relationship(back_populates="documents")
    duplicate_of: Mapped[Document | None] = relationship(remote_side=[id])

    @property
    def blobs_available(self) -> bool:
        """May the image and the raw extraction still be read?

        They do not expire while the document waits for a review (F5).
        """
        if self.blob_path is None:
            return False
        if self.status in WAITING_FOR_REVIEW:
            return True
        return self.blob_expires_at is not None and self.blob_expires_at > utcnow()


class ApiCall(Base):
    """One row per external call attempt (F8). M1 only reads it for cost saved."""

    __tablename__ = "api_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id"), index=True)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("batches.id"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    endpoint: Mapped[str] = mapped_column(String(64))
    mode: Mapped[str | None] = mapped_column(String(32))
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16))
    http_status: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    pages_billed: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    est_cost_usd: Mapped[float | None] = mapped_column(Float)
    est_cost_usd_max: Mapped[float | None] = mapped_column(Float)
    pricing_version: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ReviewTask(Base):
    """Work a person must do on a document (F5). At most one pending task per document and type."""

    __tablename__ = "review_tasks"
    __table_args__ = (
        Index(
            "uq_review_tasks_pending",
            "document_id",
            "type",
            unique=True,
            sqlite_where=text("status = 'pending'"),
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("r"))
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    type: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default=ReviewStatus.PENDING, index=True)
    reasons_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    document: Mapped[Document] = relationship()


class ExtractedField(Base):
    """One extracted statement field or transaction cell with its evidence (F3/F4).

    `value_display` holds the masked value for PII fields; raw values stay in the
    temporary blob store.
    """

    __tablename__ = "extracted_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    scope: Mapped[str] = mapped_column(String(16))
    field_name: Mapped[str] = mapped_column(String(32))
    row_index: Mapped[int | None] = mapped_column(Integer)
    value_display: Mapped[str] = mapped_column(Text, default="")
    is_pii: Mapped[bool] = mapped_column(Boolean, default=False)
    ie_confidence: Mapped[str | None] = mapped_column(String(8))
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    bbox_json: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    grounded: Mapped[bool | None] = mapped_column(Boolean)
    validation_flags_json: Mapped[list[dict]] = mapped_column(JSON, default=list)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    human_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
