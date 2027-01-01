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


class GateFlag(StrEnum):
    """Why an extracted value needs review: one code per F4 rule (two for grounding)."""

    IE_LOW_CONFIDENCE = "ie_low_confidence"  # rule 1
    OCR_LOW_CONFIDENCE = "ocr_low_confidence"  # rule 2
    GROUNDING_MISMATCH = "grounding_mismatch"  # rule 3
    NOT_GROUNDED = "not_grounded"  # rule 3: no location, or no OCR words there
    INVALID_FORMAT = "invalid_format"  # rule 4
    REQUIRED_MISSING = "required_missing"  # rule 5
    BALANCE_MISMATCH = "balance_mismatch"  # rule 6
    DEPOSIT_TOTAL_MISMATCH = "deposit_total_mismatch"  # rule 7
    ROW_STRUCTURE = "row_structure"  # rule 8
    ROW_MISALIGNED = "row_misaligned"  # rule 9


class FieldScope(StrEnum):
    DOCUMENT = "document"
    TRANSACTION_CELL = "transaction_cell"
