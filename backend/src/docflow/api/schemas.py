"""API request/response models. Mirrored in frontend/src/api/types.ts."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from docflow.domain.bank_statement import RowType

DuplicateKind = Literal["file", "content_full", "content_partial"]


class OverlapInfo(BaseModel):
    total: int
    existing: int
    new: int


class DuplicateInfo(BaseModel):
    kind: DuplicateKind
    matched_document_id: str
    matched_batch_id: str
    matched_filename: str
    matched_at: datetime
    overlap: OverlapInfo | None = None
    cost_saved_usd: float | None = None


class UploadedDocument(BaseModel):
    id: str
    filename: str
    status: str
    duplicate: DuplicateInfo | None = None


class UploadResponse(BaseModel):
    batch_id: str
    documents: list[UploadedDocument]


class FileErrorOut(BaseModel):
    filename: str
    code: str
    message: str


class UploadErrorResponse(BaseModel):
    """Body of a rejected upload (HTTP 422); nothing from the request was stored."""

    message: str
    errors: list[FileErrorOut]


class BatchOut(BaseModel):
    id: str
    name: str | None
    created_at: datetime


class ClassificationOut(BaseModel):
    """F2 result. `label_final` is null while the document waits for review."""

    label_model: str | None
    confidence: float | None
    label_final: str | None
    label_source: str | None


class DocumentOut(BaseModel):
    id: str
    batch_id: str
    filename: str
    status: str
    created_at: datetime
    has_image: bool
    duplicate: DuplicateInfo | None = None
    classification: ClassificationOut | None = None
    failed_stage: str | None = None
    error_code: str | None = None
    pending_review_task_id: str | None = None


class BatchDetail(BatchOut):
    status_counts: dict[str, int]
    documents: list[DocumentOut]


# --- review (F5) -------------------------------------------------------------

ReviewTypeName = Literal["classification", "extraction"]
ReviewStatusName = Literal["pending", "resolved", "discarded"]
# The four labels plus `others` ("none of these"), which ends in DONE_UNSUPPORTED.
ClassificationLabel = Literal["invoice", "receipt", "passport", "bank_statement", "others"]


class ReviewTaskOut(BaseModel):
    id: str
    type: ReviewTypeName
    status: ReviewStatusName
    reasons: list[str]
    created_at: datetime
    resolved_at: datetime | None
    document: DocumentOut


class FlagOut(BaseModel):
    code: str
    detail: str


class ExtractedValueOut(BaseModel):
    """A value with its evidence. `value` is unmasked: the reviewer compares it with the page."""

    name: str
    value: str
    ie_confidence: str | None
    ocr_confidence: float | None
    page: int | None
    boxes: list[tuple[float, float, float, float]]  # x0, y0, x1, y1, page-normalized
    flags: list[FlagOut]


class ExtractedRowOut(BaseModel):
    index: int
    date_carried: bool  # no date is printed: `date` is empty and the row takes the one above
    cells: list[ExtractedValueOut]


class ExtractionOut(BaseModel):
    fields: list[ExtractedValueOut]
    rows: list[ExtractedRowOut]


class ReviewTaskDetail(ReviewTaskOut):
    """`extraction` is set while an extraction task is pending and its values are available."""

    extraction: ExtractionOut | None = None
    can_discard: bool = False


CellText = Annotated[str, Field(max_length=1000)]


class StatementFieldsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_name: CellText
    account_number: CellText
    balance: CellText
    opening_balance: CellText = ""
    deposit_amount: CellText
    bank_name: CellText


class StatementRowIn(BaseModel):
    """A row as the reviewer left it. An empty date means "the same as the row above"."""

    model_config = ConfigDict(extra="forbid")

    source_row: int | None  # index of the extracted row; null for a row the reviewer added
    row_type: RowType
    date: CellText
    description: CellText
    debit: CellText
    credit: CellText
    balance: CellText


class StatementValuesIn(BaseModel):
    """All values, corrected. An extracted row that is left out is removed."""

    model_config = ConfigDict(extra="forbid")

    fields: StatementFieldsIn
    rows: list[StatementRowIn] = Field(max_length=1000)
    # How to read dates such as 03/05/2018; null: decide from the dates themselves.
    dayfirst: bool | None = None

    @model_validator(mode="after")
    def each_row_once(self) -> StatementValuesIn:
        used = [r.source_row for r in self.rows if r.source_row is not None]
        if len(used) != len(set(used)):
            raise ValueError("source_row is used twice")
        return self


class CheckExtraction(BaseModel):
    """Validate without saving."""

    action: Literal["check"]
    values: StatementValuesIn


class ConfirmExtraction(BaseModel):
    action: Literal["confirm"]
    values: StatementValuesIn


class DiscardExtraction(BaseModel):
    action: Literal["discard"]


ExtractionDecision = Annotated[
    CheckExtraction | ConfirmExtraction | DiscardExtraction, Field(discriminator="action")
]


class ValueIssue(FlagOut):
    path: str  # "balance" or "transactions[3].credit", counting the submitted rows
    blocking: bool  # fails format validation, so the values cannot be confirmed


class ExtractionCheckOut(BaseModel):
    issues: list[ValueIssue]
    balances_checked: int
    date_order_unclear: bool


class ExtractionDecisionResult(BaseModel):
    document_status: str
    check: ExtractionCheckOut | None  # null after a discard


class InvalidExtraction(BaseModel):
    """Body of a rejected confirmation (HTTP 422); nothing was saved."""

    message: str
    check: ExtractionCheckOut


class ClassificationDecision(BaseModel):
    label: ClassificationLabel


class ClassificationDecisionResult(BaseModel):
    task: ReviewTaskOut
    document_status: str


class RetryResult(BaseModel):
    document_id: str
    status: str
