from enum import StrEnum


class DocumentLabel(StrEnum):
    INVOICE = "invoice"
    RECEIPT = "receipt"
    PASSPORT = "passport"
    BANK_STATEMENT = "bank_statement"


class ReviewKind(StrEnum):
    CLASSIFICATION = "classification"
    EXTRACTION = "extraction"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    RESOLVED = "resolved"
    DISCARDED = "discarded"


class LabelSource(StrEnum):
    MODEL = "model"
    HUMAN = "human"
