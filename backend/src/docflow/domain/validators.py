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
    """Check rows assuming they are in chronological order."""
    checked = 0
    bad: list[int] = []
    for i in range(1, len(rows)):
        prev, cur = rows[i - 1], rows[i]
        if prev.balance is None or cur.balance is None:
            continue
        if cur.debit is None and cur.credit is None:
            continue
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
