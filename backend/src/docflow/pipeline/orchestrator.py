"""Per-document pipeline runner with batch fan-out (bounded concurrency).

Feature: F2 and F5 classification review (M2); F3/F4 extraction and gate (M3);
F5 extraction review (M4).

Each document is claimed with a conditional status update before work starts, so a
document is processed by one worker only, and a review decision resumes it exactly once.

TODO:
- Resume documents left in UPLOADED/CLASSIFYING/EXTRACTING after a restart
- Record processing_events per stage (M6)
"""
from __future__ import annotations

import logging
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session, sessionmaker

from docflow.domain.classification_policy import final_action
from docflow.domain.enums import LabelSource, ReviewStatus, ReviewType
from docflow.domain.extraction import ExtractionResult
from docflow.pipeline.states import DocumentStatus as S
from docflow.pipeline.steps import classify as classify_step
from docflow.pipeline.steps import extract as extract_step
from docflow.pipeline.steps import gate as gate_step
from docflow.pipeline.steps import review as review_step
from docflow.storage.blob_store import BlobStore
from docflow.storage.models import Document, ReviewTask
from docflow.storage.repositories import documents_repo, review_repo

log = logging.getLogger(__name__)

# Where a manual retry resumes a FAILED document.
RETRY_TARGETS = {classify_step.STAGE: S.CLASSIFYING, extract_step.STAGE: S.EXTRACTING}


class NotFound(Exception):
    pass


class Conflict(Exception):
    """The request does not fit the current state (already resolved, wrong status…)."""


class Pipeline:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        blobs: BlobStore,
        classifier: classify_step.Classifier,
        ocr_reader: extract_step.OcrReader,
        extractor: extract_step.Extractor,
        *,
        tau_cls: float,
        tau_ocr: float,
        max_concurrency: int,
    ) -> None:
        self.session_factory = session_factory
        self.blobs = blobs
        self.classifier = classifier
        self.ocr_reader = ocr_reader
        self.extractor = extractor
        self.tau_cls = tau_cls
        self.tau_ocr = tau_ocr
        self.max_concurrency = max(1, max_concurrency)
        # One slot per running document, shared by uploads, review decisions and retries.
        # Held for one step at a time: never call start_extraction while holding a slot.
        self._slots = threading.BoundedSemaphore(self.max_concurrency)

    # --- running documents ---------------------------------------------------

    def process_documents(self, document_ids: list[str]) -> None:
        """Run newly uploaded documents. `_slots` bounds the total over all uploads."""
        if len(document_ids) <= 1 or self.max_concurrency == 1:
            for document_id in document_ids:
                self.process_document(document_id)
            return
        workers = min(self.max_concurrency, len(document_ids))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="pipeline") as pool:
            list(pool.map(self.process_document, document_ids))

    def process_document(self, document_id: str) -> None:
        with self.session_factory() as session:
            claimed = documents_repo.claim(session, document_id, S.UPLOADED, S.CLASSIFYING)
            session.commit()
        if claimed:
            self.classify_document(document_id)

    def classify_document(self, document_id: str) -> None:
        """Classify a document already in CLASSIFYING, then continue if it is final."""
        try:
            with self._slots, self.session_factory() as session:
                doc = session.get(Document, document_id)
                if doc is None or doc.status != S.CLASSIFYING:
                    return
                status = classify_step.run(
                    session, doc, classifier=self.classifier, blobs=self.blobs, tau_cls=self.tau_cls
                )
                session.commit()
        except Exception:
            log.exception("classification crashed for %s", document_id)
            self._mark_crashed(document_id, S.CLASSIFYING, classify_step.STAGE)
            return
        if status == S.EXTRACTING:
            self.start_extraction(document_id)

    def start_extraction(self, document_id: str) -> None:
        """Run OCR, IE and the gate for a document in EXTRACTING.

        Called exactly once per document that reaches EXTRACTING, whether the label came
        from the model or a reviewer.
        """
        try:
            with self._slots, self.session_factory() as session:
                doc = session.get(Document, document_id)
                if doc is None or doc.status != S.EXTRACTING:
                    return
                extraction = extract_step.run(
                    session,
                    doc,
                    ocr_reader=self.ocr_reader,
                    extractor=self.extractor,
                    blobs=self.blobs,
                )
                # Keep the api_calls rows of paid calls even if the gate crashes.
                session.commit()
                if extraction is not None:
                    gate_step.run(session, doc, extraction, tau_ocr=self.tau_ocr)
                    session.commit()
        except Exception as exc:  # noqa: BLE001 - reported below without its message
            # Exception messages may quote extracted values, so only the type is logged.
            log.error(
                "extraction crashed for %s: %s\n%s",
                document_id,
                type(exc).__name__,
                "".join(traceback.format_tb(exc.__traceback__)),
            )
            self._mark_crashed(document_id, S.EXTRACTING, extract_step.STAGE)

    def _mark_crashed(self, document_id: str, running: S, stage: str) -> None:
        """An unexpected error must not leave a document stuck in a running state."""
        with self.session_factory() as session:
            doc = session.get(Document, document_id)
            if doc is not None and doc.status == running:
                doc.status = S.FAILED
                doc.failed_stage = stage
                doc.error_code = "internal_error"
                session.commit()

    # --- human decisions -----------------------------------------------------

    def resolve_classification(self, session: Session, task_id: str, label: str) -> S:
        """Apply a reviewer's label and return the document's next status. Commits.

        The caller starts extraction when the result is EXTRACTING.
        """
        doc = self._open_task(session, task_id, ReviewType.CLASSIFICATION)
        target = classify_step.next_status(final_action(label))
        self._close_task(
            session, task_id, doc.id, ReviewStatus.RESOLVED, S.CLASSIFICATION_REVIEW, target
        )
        doc.cls_label_final = label
        doc.cls_label_source = LabelSource.HUMAN
        session.commit()
        return target

    def check_extraction(
        self, session: Session, task_id: str, values: review_step.SubmittedValues
    ) -> review_step.Review:
        """Run the value rules on a reviewer's values without saving anything."""
        doc = self._open_task(session, task_id, ReviewType.EXTRACTION)
        return review_step.review(self._extracted(doc), values)

    def confirm_extraction(
        self, session: Session, task_id: str, values: review_step.SubmittedValues
    ) -> review_step.Review:
        """Accept a reviewer's values (F5). Commits, unless a value fails format validation.

        Nothing is saved when the returned review is `blocked`.
        """
        doc = self._open_task(session, task_id, ReviewType.EXTRACTION)
        review = review_step.review(self._extracted(doc), values)
        if review.blocked:
            return review
        self._close_task(
            session, task_id, doc.id, ReviewStatus.RESOLVED, S.EXTRACTION_REVIEW, S.CONFIRMED
        )
        review_step.save(session, doc.id, review, blobs=self.blobs)
        session.commit()
        return review

    def discard_extraction(self, session: Session, task_id: str) -> None:
        """Drop a statement whose transactions are all stored already (F1 level 2). Commits."""
        doc = self._open_task(session, task_id, ReviewType.EXTRACTION)
        if not review_step.can_discard(doc):
            raise Conflict("Only a statement whose transactions all exist already can be discarded.")
        self._close_task(
            session,
            task_id,
            doc.id,
            ReviewStatus.DISCARDED,
            S.EXTRACTION_REVIEW,
            S.DISCARDED_DUPLICATE,
        )
        session.commit()

    def _extracted(self, doc: Document) -> ExtractionResult:
        result = review_step.load_extraction(doc, self.blobs)
        if result is None:
            raise Conflict("The extracted values are no longer available.")
        return result

    @staticmethod
    def _open_task(session: Session, task_id: str, review_type: ReviewType) -> Document:
        """The document of a pending task of this type."""
        task = session.get(ReviewTask, task_id)
        if task is None:
            raise NotFound("Review task not found.")
        if task.type != review_type:
            raise Conflict(f"This is not a review task of type {review_type.value}.")
        if task.status != ReviewStatus.PENDING:
            raise Conflict("This review task is already closed.")
        return task.document

    @staticmethod
    def _close_task(
        session: Session, task_id: str, document_id: str, status: ReviewStatus, current: S, target: S
    ) -> None:
        """Close the task and move its document on; only one of two concurrent decisions can."""
        if not review_repo.close_pending(session, task_id, status):
            session.rollback()
            raise Conflict("This review task is already closed.")
        if not documents_repo.claim(session, document_id, current, target):
            session.rollback()
            raise Conflict("The document is no longer waiting for this review.")

    def retry(self, session: Session, document_id: str) -> S:
        """Move a FAILED document back to the stage that failed. Commits.

        The caller then runs `resume(document_id, status)`.
        """
        doc = session.get(Document, document_id)
        if doc is None:
            raise NotFound("Document not found.")
        if doc.status != S.FAILED:
            raise Conflict("Only failed documents can be retried.")
        target = RETRY_TARGETS.get(doc.failed_stage or "")
        if target is None:
            raise Conflict(f"Cannot resume from stage {doc.failed_stage!r}.")
        if not documents_repo.claim(session, document_id, S.FAILED, target):
            session.rollback()
            raise Conflict("The document is already being retried.")
        doc.failed_stage = None
        doc.error_code = None
        session.commit()
        return target

    def resume(self, document_id: str, status: S) -> None:
        if status == S.CLASSIFYING:
            self.classify_document(document_id)
        elif status == S.EXTRACTING:
            self.start_extraction(document_id)
