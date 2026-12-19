"""Extraction schema for bank statements (docs/design.md, F3)."""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from docflow.domain.partial_date import PartialDate

RowType = Literal["opening", "transaction", "closing"]
ROW_TYPES: tuple[str, ...] = ("opening", "transaction", "closing")

_OPENING = re.compile(
    r"\b(b/f|brought forward|opening balance|start(ing)? balance|balance forward|previous balance)\b",
    re.IGNORECASE,
)
_CLOSING = re.compile(
    r"\b(c/f|carried forward|closing balance|end(ing)? balance|balance carried)\b", re.IGNORECASE
)


class Transaction(BaseModel):
    """One row of the transaction table, as printed.

    Opening and closing balance rows are kept (row_type "opening" / "closing") so the
    running balance can be checked from the first movement to the last. Only
    "transaction" rows are movements: persist and fingerprint only those.
    """

    # The year may be missing ("1 Sept."); accepts a date, "YYYY-MM-DD" or "--MM-DD".
    date: PartialDate | None = None
    description: str = ""
    debit: Decimal | None = None
    credit: Decimal | None = None
    balance: Decimal | None = None
    row_type: RowType = "transaction"

    @property
    def is_movement(self) -> bool:
        return self.row_type == "transaction"


def infer_row_type(row_type: object, description: object, has_amount: bool) -> RowType:
    """Use the model's row_type when valid; otherwise infer it from the description.

    A row that moves money is always a transaction, whatever its wording.
    """
    value = str(row_type or "").strip().lower()
    if value in ROW_TYPES:
        return value  # type: ignore[return-value]
    if not has_amount:
        text = str(description or "")
        if _OPENING.search(text):
            return "opening"
        if _CLOSING.search(text):
            return "closing"
    return "transaction"


class BankStatementFields(BaseModel):
    owner_name: str | None = None
    account_number: str | None = None  # the statement owner's own account
    balance: Decimal | None = None
    deposit_amount: Decimal | None = None  # semantics fixed in milestone M0
    bank_name: str | None = None
    transactions: list[Transaction] = Field(default_factory=list)


# Fields whose raw values must never be persisted or logged.
PII_FIELDS = frozenset({"owner_name", "account_number"})

# Missing required fields force human review (configurable after M0).
REQUIRED_FIELDS = ("owner_name", "account_number", "balance")
