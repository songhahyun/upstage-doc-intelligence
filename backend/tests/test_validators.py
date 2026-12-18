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


def test_deposit_total_matches_credit_sum():
    from docflow.domain.validators import check_deposit_total

    assert check_deposit_total(D(500), rows()).ok is True
    res = check_deposit_total(D(90), rows())
    assert res.ok is False and res.computed == D(500)
    assert check_deposit_total(None, rows()).ok is None
    no_credits = [r.model_copy(update={"credit": None}) for r in rows()]
    assert check_deposit_total(D(1), no_credits).ok is None


def test_closing_balance_uses_chronological_last_row():
    from docflow.domain.validators import check_closing_balance

    assert check_closing_balance(D(1200), rows()).ok is True
    assert check_closing_balance(D(1000), rows()).ok is False
    newest_first = list(reversed(rows()))
    assert check_closing_balance(D(1200), newest_first, order="reversed").ok is True
    assert check_closing_balance(None, rows()).ok is None
