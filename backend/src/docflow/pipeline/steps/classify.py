"""Classification step (F2): call Classify, store label and confidence, route the document.

The document must already be `CLASSIFYING`. Outcomes:
- review → `CLASSIFICATION_REVIEW` with a pending classification review task
- unsupported → `DONE_UNSUPPORTED`; extract → `EXTRACTING` (the caller starts extraction)
- failure → `FAILED` with `failed_stage = classify` and an `error_code`
Every HTTP attempt is written to `api_calls`, whatever the outcome.
"""
from __future__ import annotations

from typing import Protocol

from sqlalchemy.orm import Session

from docflow.clients.base import OnAttempt
from docflow.clients.upstage_classify import ClassificationResult, ClassifyError
from docflow.cost.usage_recorder import record_attempt
from docflow.domain.classification_policy import RouteAction, route
from docflow.domain.enums import LabelSource, ReviewType
from docflow.pipeline.states import DocumentStatus as S
from docflow.pipeline.states import check_transition
from docflow.storage.blob_store import BlobStore
from docflow.storage.models import Document
from docflow.storage.repositories import review_repo

STAGE = "classify"


class Classifier(Protocol):
    def classify(self, image: bytes, *, on_attempt: OnAttempt) -> ClassificationResult: ...


def run(
    session: Session,
    doc: Document,
    *,
    classifier: Classifier,
    blobs: BlobStore,
    tau_cls: float,
) -> S:
    """Classify one document and set its next status. Returns that status; does not commit."""
    image = blobs.get(doc.blob_path) if doc.blob_path else None
    if image is None:
        return fail(doc, "image_missing")

    def on_attempt(attempt) -> None:
        record_attempt(session, attempt, document_id=doc.id, batch_id=doc.batch_id)

    try:
        result = classifier.classify(image, on_attempt=on_attempt)
    except ClassifyError as exc:
        return fail(doc, exc.code)

    doc.cls_label_model = result.label
    doc.cls_confidence = result.confidence
    decision = route(result, tau_cls)
    if decision.action == RouteAction.REVIEW:
        review_repo.create_task(
            session, doc.id, ReviewType.CLASSIFICATION, [r.value for r in decision.reasons]
        )
        return set_status(doc, S.CLASSIFICATION_REVIEW)

    doc.cls_label_final = result.label
    doc.cls_label_source = LabelSource.MODEL
    return set_status(doc, next_status(decision.action))


def next_status(action: RouteAction) -> S:
    return S.EXTRACTING if action == RouteAction.EXTRACT else S.DONE_UNSUPPORTED


def set_status(doc: Document, target: S) -> S:
    check_transition(doc.status, target)
    doc.status = target
    return target


def fail(doc: Document, error_code: str) -> S:
    set_status(doc, S.FAILED)
    doc.failed_stage = STAGE
    doc.error_code = error_code
    return S.FAILED
