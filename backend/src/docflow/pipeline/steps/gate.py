"""Gate step (F4): store the extracted values and route the document.

- no value needs review → `AUTO_APPROVED`
- otherwise → `EXTRACTION_REVIEW` with a pending extraction review task that lists the reasons
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from docflow.domain.confidence import evaluate
from docflow.domain.enums import ReviewType
from docflow.pipeline.states import DocumentStatus as S
from docflow.pipeline.states import check_transition
from docflow.pipeline.steps.extract import Extraction
from docflow.storage.models import Document
from docflow.storage.repositories import extracted_fields_repo, review_repo


def run(session: Session, doc: Document, extraction: Extraction, *, tau_ocr: float) -> S:
    """Decide and set the next status. Returns that status; does not commit."""
    decision = evaluate(extraction.result, extraction.ocr, tau_ocr)
    extracted_fields_repo.replace_for_document(session, doc.id, extraction.result, decision)
    target = S.AUTO_APPROVED if decision.passed else S.EXTRACTION_REVIEW
    if not decision.passed:
        review_repo.create_task(session, doc.id, ReviewType.EXTRACTION, decision.reasons)
    check_transition(doc.status, target)
    doc.status = target
    return target
