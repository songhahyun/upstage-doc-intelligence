"""Document state machine (docs/design.md, section 2.2)."""
from __future__ import annotations

from enum import StrEnum


class DocumentStatus(StrEnum):
    UPLOADED = "UPLOADED"
    DUPLICATE_FILE = "DUPLICATE_FILE"
    CLASSIFYING = "CLASSIFYING"
    CLASSIFICATION_REVIEW = "CLASSIFICATION_REVIEW"
    DONE_UNSUPPORTED = "DONE_UNSUPPORTED"
    EXTRACTING = "EXTRACTING"
    EXTRACTION_REVIEW = "EXTRACTION_REVIEW"
    AUTO_APPROVED = "AUTO_APPROVED"
    CONFIRMED = "CONFIRMED"
    STORED = "STORED"
    DISCARDED_DUPLICATE = "DISCARDED_DUPLICATE"
    FAILED = "FAILED"


S = DocumentStatus

ALLOWED_TRANSITIONS: dict[DocumentStatus, frozenset[DocumentStatus]] = {
    S.UPLOADED: frozenset({S.DUPLICATE_FILE, S.CLASSIFYING}),
    S.CLASSIFYING: frozenset(
        {S.CLASSIFICATION_REVIEW, S.DONE_UNSUPPORTED, S.EXTRACTING, S.FAILED}
    ),
    S.CLASSIFICATION_REVIEW: frozenset({S.DONE_UNSUPPORTED, S.EXTRACTING}),
    S.EXTRACTING: frozenset({S.AUTO_APPROVED, S.EXTRACTION_REVIEW, S.FAILED}),
    S.EXTRACTION_REVIEW: frozenset({S.CONFIRMED, S.DISCARDED_DUPLICATE}),
    S.AUTO_APPROVED: frozenset({S.STORED, S.FAILED}),
    S.CONFIRMED: frozenset({S.STORED, S.FAILED}),
    S.FAILED: frozenset({S.CLASSIFYING, S.EXTRACTING}),
    # Terminal states
    S.DUPLICATE_FILE: frozenset(),
    S.DONE_UNSUPPORTED: frozenset(),
    S.STORED: frozenset(),
    S.DISCARDED_DUPLICATE: frozenset(),
}

TERMINAL_STATES = frozenset(
    status for status, nxt in ALLOWED_TRANSITIONS.items() if not nxt
)

# Waiting for a person, which has no time limit: the image and the extracted values stay readable.
WAITING_FOR_REVIEW = frozenset({S.CLASSIFICATION_REVIEW, S.EXTRACTION_REVIEW})


def can_transition(current: DocumentStatus, target: DocumentStatus) -> bool:
    return target in ALLOWED_TRANSITIONS[current]


class InvalidTransition(Exception):
    pass


def check_transition(current: str, target: DocumentStatus) -> None:
    """Raise InvalidTransition unless `current -> target` is allowed."""
    if not can_transition(DocumentStatus(current), target):
        raise InvalidTransition(f"{current} -> {target} is not allowed")
