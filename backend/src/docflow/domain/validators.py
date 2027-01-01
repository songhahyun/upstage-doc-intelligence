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


def _computed_balances(
    rows: list[Transaction], opening: Decimal | None = None
) -> list[Decimal | None]:
    """The balance after each row, from the last balance printed above it and the amounts since.

    Rows must be in chronological order. Many statements print the balance only once a day,
    so the amounts of rows without one are carried on to the next printed balance. `opening` is
    the balance before the first row, if it is known from elsewhere. None: there is no balance
    to start from.
    """
    out: list[Decimal | None] = []
    balance = opening
    for row in rows:
        if row.row_type == "opening":
            computed = None  # starts a new count
        elif row.row_type == "closing" or balance is None:
            computed = balance
        else:
            computed = balance + (row.credit or ZERO) - (row.debit or ZERO)
        out.append(computed)
        balance = computed if row.balance is None else row.balance
    return out


def _mismatches(
    rows: list[Transaction], tol: Decimal, opening: Decimal | None
) -> tuple[int, dict[int, Decimal]]:
    """Check rows assuming they are in chronological order.

    A closing row must repeat the balance after the last movement; an opening row only seeds
    it. Returns how many were checked, and the computed balance of each row that differs.
    """
    checked = 0
    bad: dict[int, Decimal] = {}
    for i, (row, expected) in enumerate(zip(rows, _computed_balances(rows, opening), strict=True)):
        if expected is None or row.balance is None:
            continue
        if row.is_movement and row.debit is None and row.credit is None:
            continue
        checked += 1
        if abs(expected - row.balance) > tol:
            bad[i] = expected
    return checked, bad


def _summary_opening(rows: list[Transaction], opening: Decimal | None) -> Decimal | None:
    has_row = any(r.row_type == "opening" and r.balance is not None for r in rows)
    return None if has_row else opening


def reconcile_running_balance(
    rows: list[Transaction], tol: Decimal = Decimal("0.01"), *, opening: Decimal | None = None
) -> ReconcileResult:
    """Every printed balance equals the one before it plus credits minus debits since then.

    Statements may list the newest row first, so both orders are tried and the one
    with fewer mismatches wins. `opening` is the opening balance from a printed summary; an
    opening row in the table comes first.
    """
    n = len(rows)
    opening = _summary_opening(rows, opening)
    if n < 2 and opening is None:
        return ReconcileResult("unchecked", 0, [])
    checked_fwd, bad_fwd = _mismatches(rows, tol, opening)
    checked_rev, bad_rev = _mismatches(list(reversed(rows)), tol, opening)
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


def closing_row_balance(rows: list[Transaction]) -> Decimal | None:
    return next(
        (r.balance for r in rows if r.row_type == "closing" and r.balance is not None), None
    )


def check_closing_balance(
    balance: Decimal | None,
    rows: list[Transaction],
    order: str = "as_printed",
    tol: Decimal = Decimal("0.01"),
    *,
    opening: Decimal | None = None,
) -> TotalCheck:
    """The statement balance must equal the closing row or the balance after the last movement.

    One of the two is enough: whether the closing row itself adds up is checked with the
    running balance, and a mismatch there is reported on that row. `computed` is the closing
    row's balance when there is one. `order` is ReconcileResult.order: for "reversed" (newest
    first) the last movement is printed first.
    """
    chronological = list(reversed(rows)) if order == "reversed" else rows
    last: Decimal | None = None
    computed_balances = _computed_balances(chronological, _summary_opening(rows, opening))
    for row, computed in zip(chronological, computed_balances, strict=True):
        if row.is_movement:
            last = computed if row.balance is None else row.balance
    closing = closing_row_balance(rows)
    known = [b for b in (closing, last) if b is not None]
    if balance is None or not known:
        return TotalCheck(None, balance, None)
    return TotalCheck(any(abs(balance - b) <= tol for b in known), balance, known[0])


# --- Rules 4, 5 and 8 on the printed values (paths: "balance", "transactions[3].credit") ---

_AMOUNT_FIELDS = ("opening_balance", "balance", "deposit_amount")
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
      newest row is printed first (ReconcileResult.newest_first);
    - a transaction row with an amount but no description, when other rows have one: the
      descriptions were probably read one line off;
    - a transaction row with both a debit and a credit: probably two rows read as one.
      The running balance cannot show this, because the sum is the same.
    Rows are as prepare_rows returns them.
    """
    problems: dict[str, str] = {}
    misplaced = f"row {'above' if newest_first else 'after'} the closing row"
    described = any(
        r.get("row_type", "transaction") == "transaction" and not _blank(r.get("description"))
        for r in rows
    )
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
            elif described and _blank(row.get("description")):
                problems[f"transactions[{i}].description"] = "amount without a description"
            if _moves_money(row.get("debit")) and _moves_money(row.get("credit")):
                for col in ("debit", "credit"):
                    problems[f"transactions[{i}].{col}"] = "both a debit and a credit"
        closed = closed or row_type == "closing"
    return problems


def _moves_money(value: object) -> bool:
    return not is_empty_amount(value) and Decimal(normalize_amount(value) or 0) != 0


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
