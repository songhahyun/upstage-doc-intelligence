"""Tidy the transaction rows Information Extract returns (docs/design.md, F3).

IE returns table rows as printed. Two rules from evals/LABELING.md are applied
here so the pipeline and the evals see the same rows:

- every row gets a valid `row_type`: from its amounts, then from the label in its
  date and description cells (an "End balance" label can sit in the date
  column), then from the model (bank_statement.infer_row_type);
- a transaction row that prints no date takes the date of the nearest
  transaction row above it, and is marked `date_carried` because no word on
  the page backs that date. A row with no amount at all takes no date: it is
  more likely a footer or a notice read as a row (validators.check_rows).

Rows are plain dicts with the schema's keys; values are left as printed.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from docflow.domain.bank_statement import Transaction, infer_row_type
from docflow.domain.parsing import detect_dayfirst, is_empty_amount, parse_amount, parse_date


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def prepare_rows(
    rows: list[dict], parse_amount: Callable[[object], Decimal | None]
) -> list[dict]:
    """Return new row dicts with `row_type` set and missing dates carried down."""
    typed: list[dict] = []
    for row in rows:
        # An unreadable amount ("13:00") still means that money moved.
        moved = any(
            not is_empty_amount(row.get(k)) and parse_amount(row.get(k)) != 0
            for k in ("debit", "credit")
        )
        label = " ".join(
            str(row.get(k)) for k in ("date", "description") if not _is_blank(row.get(k))
        )
        typed.append({**row, "row_type": infer_row_type(row.get("row_type"), label, moved)})
    return carry_dates(typed)


def carry_dates(rows: list[dict]) -> list[dict]:
    """Return new row dicts where a transaction without a date takes the one above it.

    Row types are kept, so this also suits rows a reviewer has corrected.
    """
    out: list[dict] = []
    last_date: object = None
    for row in rows:
        new = dict(row)
        has_amount = any(not _is_blank(row.get(k)) for k in ("debit", "credit", "balance"))
        if new["row_type"] == "transaction":
            # a row with no amount (a footer read as a row) gets no date: a carried
            # date would make it look like a real transaction
            if _is_blank(new.get("date")) and last_date is not None and has_amount:
                new["date"] = last_date
                new["date_carried"] = True
            elif not _is_blank(new.get("date")):
                last_date = new["date"]
        out.append(new)
    return out


def to_transactions(rows: list[dict], *, dayfirst: bool | None = None) -> list[Transaction]:
    """Typed rows for the arithmetic checks; unreadable values become None (rule 4 flags them).

    `dayfirst` is a reviewer's answer; without one the order is detected from the dates.
    """
    if dayfirst is None:
        dayfirst = detect_dayfirst(row.get("date") for row in rows)
    return [
        Transaction(
            date=parse_date(row.get("date"), dayfirst=dayfirst),
            description=str(row.get("description") or ""),
            debit=parse_amount(row.get("debit")),
            credit=parse_amount(row.get("credit")),
            balance=parse_amount(row.get("balance")),
            row_type=row.get("row_type") or "transaction",
        )
        for row in rows
    ]
