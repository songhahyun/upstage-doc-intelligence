"""Independent validators used by the confidence gate (docs/design.md, F4)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from docflow.domain.bank_statement import REQUIRED_FIELDS, Transaction
from docflow.domain.parsing import (
    detect_dayfirst,
    has_ambiguous_order,
    is_empty_amount,
    normalize_amount,
    parse_date,
)

ZERO = Decimal(0)


@dataclass(frozen=True)
class ReconcileResult:
    order: str  # "as_printed" | "reversed" | "unchecked"
    checked: int
    mismatches: list[int]  # indexes into the original (as printed) row list
    expected: dict[int, Decimal] = field(default_factory=dict)  # mismatch -> computed balance

    @property
    def newest_first(self) -> bool:
        """Reversed, and most balances add up that way. When few do, `order` is a guess."""
        return self.order == "reversed" and 2 * len(self.mismatches) < self.checked


def _mismatches(rows: list[Transaction], tol: Decimal) -> tuple[int, dict[int, Decimal]]:
    """Check rows assuming they are in chronological order.

    A closing row must repeat the previous balance; an opening row only seeds it.
    Returns how many were checked, and the computed balance of each row that differs.
    """
    checked = 0
    bad: dict[int, Decimal] = {}
    for i in range(1, len(rows)):
        prev, cur = rows[i - 1], rows[i]
        if prev.balance is None or cur.balance is None:
            continue
        if cur.row_type == "closing":
            expected = prev.balance
        elif cur.row_type == "opening" or (cur.debit is None and cur.credit is None):
            continue
        else:
            expected = prev.balance + (cur.credit or ZERO) - (cur.debit or ZERO)
        checked += 1
        if abs(expected - cur.balance) > tol:
            bad[i] = expected
    return checked, bad


def reconcile_running_balance(
    rows: list[Transaction], tol: Decimal = Decimal("0.01")
) -> ReconcileResult:
    """balance[i] == balance[i-1] + credit[i] - debit[i], in printed or reversed order.

    Statements may list the newest row first, so both orders are tried and the one
    with fewer mismatches wins.
    """
    n = len(rows)
    if n < 2:
        return ReconcileResult("unchecked", 0, [])
    checked_fwd, bad_fwd = _mismatches(rows, tol)
    checked_rev, bad_rev = _mismatches(list(reversed(rows)), tol)
    if checked_fwd == 0 and checked_rev == 0:
        return ReconcileResult("unchecked", 0, [])
    if len(bad_fwd) <= len(bad_rev):
        return ReconcileResult("as_printed", checked_fwd, sorted(bad_fwd), bad_fwd)
    mapped = {n - 1 - i: expected for i, expected in bad_rev.items()}
    return ReconcileResult("reversed", checked_rev, sorted(mapped), mapped)


@dataclass(frozen=True)
class TotalCheck:
    ok: bool | None  # None: not enough data to check
    printed: Decimal | None
    computed: Decimal | None


def check_deposit_total(
    deposit_amount: Decimal | None, rows: list[Transaction], tol: Decimal = Decimal("0.01")
) -> TotalCheck:
    """The printed deposit total must equal the sum of the credit column.

    `deposit_amount` is the total printed on the statement (docs/api-notes.md,
    decisions); a mismatch sends the field to review rather than replacing it. No credit
    at all counts as 0, so a total above 0 is then a mismatch: the credits were missed.
    """
    computed = sum((r.credit for r in rows if r.is_movement and r.credit is not None), ZERO)
    if deposit_amount is None:
        return TotalCheck(None, deposit_amount, computed)
    return TotalCheck(abs(deposit_amount - computed) <= tol, deposit_amount, computed)


def check_closing_balance(
    balance: Decimal | None,
    rows: list[Transaction],
    order: str = "as_printed",
    tol: Decimal = Decimal("0.01"),
) -> TotalCheck:
    """The statement balance must equal the balance after the last movement.

    Closing rows are skipped: they restate the balance, and the running-balance
    check already compares them with the last movement. `order` is
    ReconcileResult.order: for "reversed" (newest first) the last movement is
    printed first.
    """
    chronological = list(reversed(rows)) if order == "reversed" else rows
    last = next(
        (r.balance for r in reversed(chronological) if r.is_movement and r.balance is not None),
        None,
    )
    if balance is None or last is None:
        return TotalCheck(None, balance, last)
    return TotalCheck(abs(balance - last) <= tol, balance, last)


# --- Rules 4, 5 and 8 on the printed values (paths: "balance", "transactions[3].credit") ---

_AMOUNT_FIELDS = ("balance", "deposit_amount")
_ROW_AMOUNTS = ("debit", "credit", "balance")
_NON_NEGATIVE = {"deposit_amount", "debit", "credit"}  # a balance can be overdrawn


def _blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


# A number printed masked: a run of bullets, dots or X, or any asterisk ("XXXXXXXX1284").
_MASKED = re.compile(r"[*•●∙·…]|\.{3,}|x{2,}", re.IGNORECASE)


def is_masked_account(value: object) -> bool:
    return not _blank(value) and _MASKED.search(str(value)) is not None


def check_required(fields: dict) -> dict[str, str]:
    """Rule 5: a required statement field is empty, or an account number is printed masked."""
    problems = {}
    for name in REQUIRED_FIELDS:
        value = fields.get(name)
        # A placeholder such as "-" or "n/a" is not a balance or an account number.
        if _blank(value) or (name != "owner_name" and is_empty_amount(value)):
            problems[name] = "required field missing"
    if is_masked_account(fields.get("account_number")):
        problems["account_number"] = "account number is printed masked"
    return problems


def check_rows(rows: list[dict], *, newest_first: bool = False) -> dict[str, str]:
    """Rule 8, row structure: rows that are missing what their row type needs.

    - an opening or closing row without a balance: the balance is the point of
      the row (an "End balance" amount the model attached to the row above);
    - a transaction row with no amount at all: more likely a footer or a notice
      read as a row than a transaction;
    - a transaction row on the wrong side of the closing row: nothing follows the
      end balance. It must not be below it, or above it when the
      newest row is printed first (ReconcileResult.newest_first).
    Rows are as prepare_rows returns them.
    """
    problems: dict[str, str] = {}
    misplaced = f"row {'above' if newest_first else 'after'} the closing row"
    closed = False
    chronological = list(enumerate(rows))
    if newest_first:
        chronological.reverse()
    for i, row in chronological:
        row_type = row.get("row_type", "transaction")
        if row_type in ("opening", "closing") and is_empty_amount(row.get("balance")):
            problems[f"transactions[{i}].balance"] = f"{row_type} row without a balance"
        if row_type == "transaction":
            if all(is_empty_amount(row.get(col)) for col in _ROW_AMOUNTS):
                problems[f"transactions[{i}].description"] = "row without any amount"
            elif closed:
                problems[f"transactions[{i}].description"] = misplaced
        closed = closed or row_type == "closing"
    return problems


def _amount_problem(name: str, value: object) -> str | None:
    if is_empty_amount(value):
        return None
    parsed = normalize_amount(value)
    if parsed is None:
        return "not one readable amount"
    if name in _NON_NEGATIVE and Decimal(parsed) < 0:
        return "negative amount"
    return None


ORDER_UNCLEAR = "day and month order unclear"


def check_formats(
    fields: dict, rows: list[dict], *, dayfirst: bool | None = None
) -> dict[str, str]:
    """Rule 4: printed values that do not have the shape their field needs.

    Empty values pass here (rule 5 covers required ones). Dates are checked on
    transaction rows only: a balance row prints a label there ("End"), and a
    carried-down date was copied from a row that already passed. `dayfirst` is a
    reviewer's answer; without one the order is detected from the dates.
    """
    problems: dict[str, str] = {}
    owner = fields.get("owner_name")
    if not _blank(owner) and not re.search(r"[^\W\d_]", str(owner)):
        problems["owner_name"] = "name has no letters"
    account = fields.get("account_number")
    if not _blank(account) and not is_masked_account(account):  # masked: check_required
        compact = re.sub(r"[\s\-/.]", "", str(account))
        if not (compact.isalnum() and sum(c.isdigit() for c in compact) >= 4 and len(compact) <= 34):
            problems["account_number"] = "account number format"
    for name in _AMOUNT_FIELDS:
        if problem := _amount_problem(name, fields.get(name)):
            problems[name] = problem
    if dayfirst is None:
        dayfirst = detect_dayfirst(row.get("date") for row in rows)
    for i, row in enumerate(rows):
        for col in _ROW_AMOUNTS:
            if problem := _amount_problem(col, row.get(col)):
                problems[f"transactions[{i}].{col}"] = problem
        date = row.get("date")
        if (
            row.get("row_type", "transaction") == "transaction"  # "Balance B/F", "End"
            and not row.get("date_carried")
            and not _blank(date)
            and parse_date(date, dayfirst=dayfirst) is None
        ):
            unclear = dayfirst is None and has_ambiguous_order(date)
            problems[f"transactions[{i}].date"] = (
                ORDER_UNCLEAR if unclear else "date not readable"
            )
    return problems
