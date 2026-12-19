"""Independent validators used by the confidence gate (docs/design.md, F4)."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from docflow.domain.bank_statement import Transaction

ZERO = Decimal(0)


@dataclass(frozen=True)
class ReconcileResult:
    order: str  # "as_printed" | "reversed" | "unchecked"
    checked: int
    mismatches: list[int]  # indexes into the original (as printed) row list


def _mismatches(rows: list[Transaction], tol: Decimal) -> tuple[int, list[int]]:
    """Check rows assuming they are in chronological order.

    A closing row must repeat the previous balance; an opening row only seeds it.
    """
    checked = 0
    bad: list[int] = []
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
            bad.append(i)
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
    bad_rev_mapped = sorted(n - 1 - i for i in bad_rev)
    if len(bad_fwd) <= len(bad_rev_mapped):
        return ReconcileResult("as_printed", checked_fwd, bad_fwd)
    return ReconcileResult("reversed", checked_rev, bad_rev_mapped)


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
    decisions); a mismatch sends the field to review rather than replacing it.
    """
    credits = [r.credit for r in rows if r.is_movement and r.credit is not None]
    computed = sum(credits, ZERO) if credits else None
    if deposit_amount is None or computed is None:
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
