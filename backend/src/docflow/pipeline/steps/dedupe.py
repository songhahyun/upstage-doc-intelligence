"""Level 1 duplicate check: same file bytes, before any API call (F1).

The level 2 (content) check runs after extraction and is added in M5.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from docflow.api.schemas import DuplicateInfo
from docflow.storage.models import Document
from docflow.storage.repositories import documents_repo


def find_file_duplicate(session: Session, file_sha256: str) -> Document | None:
    """The original document a new upload with these bytes duplicates, if any."""
    return documents_repo.find_original_by_hash(session, file_sha256)


def duplicate_info(session: Session, document: Document) -> DuplicateInfo | None:
    """The `duplicate` object returned by the API for a document (None if not a duplicate).

    Cost saved is read at request time, so it reflects what the original has cost so far
    (the original may still be processing when the duplicate is uploaded).
    """
    original = document.duplicate_of
    if document.duplicate_kind != "file" or original is None:
        return None
    return DuplicateInfo(
        kind="file",
        matched_document_id=original.id,
        matched_batch_id=original.batch_id,
        matched_filename=original.filename,
        matched_at=original.created_at,
        overlap=None,
        cost_saved_usd=documents_repo.recorded_cost_usd(session, original.id),
    )
