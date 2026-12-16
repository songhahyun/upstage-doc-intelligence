from datetime import date
from decimal import Decimal as D

from docflow.domain.bank_statement import Transaction
from docflow.domain.fingerprint import transaction_fingerprint


def txn(**kw):
    base = {
        "date": date(2026, 1, 3),
        "description": "Coffee Shop",
        "debit": D("4.50"),
        "balance": D("95.50"),
    }
    base.update(kw)
    return Transaction(**base)


def test_description_whitespace_and_case_do_not_matter():
    assert transaction_fingerprint(txn()) == transaction_fingerprint(txn(description="  coffee   SHOP "))


def test_none_and_zero_are_equivalent_for_credit():
    assert transaction_fingerprint(txn(credit=None)) == transaction_fingerprint(txn(credit=D(0)))


def test_running_balance_distinguishes_identical_purchases():
    assert transaction_fingerprint(txn()) != transaction_fingerprint(txn(balance=D("91.00")))
