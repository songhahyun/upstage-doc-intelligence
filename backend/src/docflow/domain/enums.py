from enum import StrEnum


class DocumentLabel(StrEnum):
    INVOICE = "invoice"
    RECEIPT = "receipt"
    PASSPORT = "passport"
    BANK_STATEMENT = "bank_statement"


# The extra class declared to Classify for documents that are none of the four labels.
# A reviewer may also pick it ("none of these"); it ends in DONE_UNSUPPORTED like any
# label other than bank_statement.
OTHERS_LABEL = "others"


class ReviewType(StrEnum):
    CLASSIFICATION = "classification"
    EXTRACTION = "extraction"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    RESOLVED = "resolved"
    DISCARDED = "discarded"


class ReviewReason(StrEnum):
    """Why a document was sent to classification review (stored in reasons_json)."""

    NO_TEXT = "no_text"  # Classify rejected the image: no text detected (HTTP 400)
    OTHERS = "others"  # model answered `others`
    UNKNOWN_LABEL = "unknown_label"  # model answered a label outside the declared classes
    LOW_CONFIDENCE = "low_confidence"  # confidence < TAU_CLS
    MISSING_CONFIDENCE = "missing_confidence"  # no usable confidence in the response


class LabelSource(StrEnum):
    MODEL = "model"
    HUMAN = "human"
