"""Extraction schema for bank statements (docs/design.md, F3)."""
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from docflow.domain.partial_date import PartialDate


class Transaction(BaseModel):
    # The year may be missing ("1 Sept."); accepts a date, "YYYY-MM-DD" or "--MM-DD".
    date: PartialDate | None = None
    description: str = ""
    debit: Decimal | None = None
    credit: Decimal | None = None
    balance: Decimal | None = None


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
