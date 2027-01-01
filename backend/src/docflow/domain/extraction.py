"""Normalized result of Information Extract for one bank statement (docs/design.md, F3).

Every value has a path: "balance" for a statement field, "transactions[3].credit" for a
cell. Confidence, location and review flags all use the same paths. Values are the
printed text ("" when not printed). Values are left out of repr(): they hold personal data.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from docflow.domain.grounding import Location, OcrWord

STATEMENT_FIELDS = (
    "owner_name", "account_number", "opening_balance", "balance", "deposit_amount", "bank_name",
)
ROW_FIELDS = ("row_type", "date", "description", "debit", "credit", "balance")


def cell_path(row_index: int, name: str) -> str:
    return f"transactions[{row_index}].{name}"


@dataclass(frozen=True)
class ExtractedValue:
    path: str
    name: str
    row_index: int | None  # None for a statement field
    value: str = field(repr=False)


@dataclass(frozen=True)
class ExtractionResult:
    fields: dict[str, str] = field(repr=False)
    rows: list[dict[str, Any]] = field(repr=False)  # as prepare_rows returns them
    confidences: dict[str, str] = field(default_factory=dict)  # path -> "high" | "low"
    locations: dict[str, Location] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def values(self) -> Iterator[ExtractedValue]:
        for name in STATEMENT_FIELDS:
            yield ExtractedValue(name, name, None, self.fields.get(name, ""))
        for i, row in enumerate(self.rows):
            for name in ROW_FIELDS:
                yield ExtractedValue(cell_path(i, name), name, i, row.get(name, ""))


@dataclass(frozen=True)
class OcrResult:
    pages: list[list[OcrWord]] = field(repr=False)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)
