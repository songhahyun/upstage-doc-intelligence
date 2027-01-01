"""Extraction step (F3): call OCR and Information Extract, keep the raw responses.

The document must already be `EXTRACTING`. OCR runs first: it is the cheaper call, so a
document it cannot read costs no extraction. The raw responses hold personal data and go
to the temporary blob store only. A failure sets `FAILED` with `failed_stage = extract`.
Every HTTP attempt is written to `api_calls`, whatever the outcome.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy.orm import Session

from docflow.clients.base import OnAttempt
from docflow.clients.upstage_extract import ExtractError
from docflow.cost.usage_recorder import record_attempt
from docflow.domain.extraction import ExtractionResult, OcrResult
from docflow.pipeline.states import DocumentStatus as S
from docflow.pipeline.states import check_transition
from docflow.storage.blob_store import BlobStore, extraction_key
from docflow.storage.models import Document

STAGE = "extract"


class OcrReader(Protocol):
    def ocr(self, image: bytes, *, on_attempt: OnAttempt) -> OcrResult: ...


class Extractor(Protocol):
    def extract(self, image: bytes, *, on_attempt: OnAttempt) -> ExtractionResult: ...


@dataclass(frozen=True)
class Extraction:
    result: ExtractionResult
    ocr: OcrResult


def run(
    session: Session,
    doc: Document,
    *,
    ocr_reader: OcrReader,
    extractor: Extractor,
    blobs: BlobStore,
) -> Extraction | None:
    """Read one document. None means it failed (status already set). Does not commit."""
    image = blobs.get(doc.blob_path) if doc.blob_path else None
    if image is None:
        fail(doc, "image_missing")
        return None

    def on_attempt(attempt) -> None:
        record_attempt(session, attempt, document_id=doc.id, batch_id=doc.batch_id)

    try:
        ocr = ocr_reader.ocr(image, on_attempt=on_attempt)
        result = extractor.extract(image, on_attempt=on_attempt)
    except ExtractError as exc:
        fail(doc, exc.code)
        return None

    raw = json.dumps({"ocr": ocr.raw, "extract": result.raw}, ensure_ascii=False)
    blobs.put(extraction_key(doc.id), raw.encode("utf-8"))
    return Extraction(result, ocr)


def fail(doc: Document, error_code: str) -> None:
    check_transition(doc.status, S.FAILED)
    doc.status = S.FAILED
    doc.failed_stage = STAGE
    doc.error_code = error_code
