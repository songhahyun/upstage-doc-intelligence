"""Stable transaction fingerprint for idempotent inserts (docs/design.md, F7)."""
from __future__ import annotations

import hashlib
from decimal import Decimal

from docflow.domain.bank_statement import Transaction

ZERO = Decimal(0)
CENT = Decimal("0.01")


def _amount(value: Decimal | None) -> str:
    return str((value if value is not None else ZERO).quantize(CENT))


def transaction_fingerprint(txn: Transaction) -> str:
    description = " ".join((txn.description or "").casefold().split())
    balance = "" if txn.balance is None else str(txn.balance.quantize(CENT))
    payload = "|".join(
        [
            txn.date.isoformat() if txn.date else "",
            description,
            _amount(txn.debit),
            _amount(txn.credit),
            balance,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
