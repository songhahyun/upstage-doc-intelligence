from datetime import date
from decimal import Decimal as D

from docflow.domain.bank_statement import Transaction
from docflow.domain.validators import reconcile_running_balance


def rows():
    return [
        Transaction(date=date(2026, 1, 1), description="opening", balance=D(1000)),
        Transaction(date=date(2026, 1, 2), description="salary", credit=D(500), balance=D(1500)),
        Transaction(date=date(2026, 1, 3), description="rent", debit=D(200), balance=D(1300)),
        Transaction(date=date(2026, 1, 4), description="coffee", debit=D(100), balance=D(1200)),
    ]


def test_consistent_rows_as_printed():
    res = reconcile_running_balance(rows())
    assert res.order == "as_printed"
    assert res.mismatches == []
    assert res.checked == 3


def test_newest_first_is_detected():
    res = reconcile_running_balance(list(reversed(rows())))
    assert res.order == "reversed"
    assert res.mismatches == []


def test_corrupted_balance_is_flagged():
    data = rows()
    data[2] = data[2].model_copy(update={"balance": D(1350)})
    res = reconcile_running_balance(data)
    assert res.order == "as_printed"
    assert 2 in res.mismatches


def test_too_few_rows_are_unchecked():
    assert reconcile_running_balance(rows()[:1]).order == "unchecked"
