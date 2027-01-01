from datetime import date, datetime

import pytest

from docflow.domain.bank_statement import Transaction
from docflow.domain.fingerprint import transaction_fingerprint
from docflow.domain.partial_date import PartialDate


@pytest.mark.parametrize(
    ("text", "expected"),
    [("2013-01-11", PartialDate(2013, 1, 11)), ("--09-21", PartialDate(None, 9, 21))],
)
def test_parse_and_format_round_trip(text, expected):
    assert PartialDate.parse(text) == expected
    assert expected.isoformat() == text


@pytest.mark.parametrize("text", ["09-21", "2013-13-01", "--02-30", "2013-02-29", "21 Sept", ""])
def test_parse_rejects_bad_input(text):
    with pytest.raises(ValueError):
        PartialDate.parse(text)


def test_yearless_feb_29_is_allowed():
    assert PartialDate.parse("--02-29").day == 29


def test_year_helpers():
    yearless = PartialDate(None, 9, 21)
    assert not yearless.has_year and yearless.to_date() is None
    assert yearless.with_year(2000).to_date() == date(2000, 9, 21)


def test_transaction_accepts_date_text_and_yearless():
    assert Transaction(date=date(2013, 1, 11)).date == PartialDate(2013, 1, 11)
    assert Transaction(date=datetime(2013, 1, 11, 9, 30)).date == PartialDate(2013, 1, 11)
    assert Transaction(date="--09-21").date == PartialDate(None, 9, 21)
    assert Transaction().date is None
    with pytest.raises(ValueError):
        Transaction(date="1 Sept.")  # printed text is normalized before it reaches the model


def test_transaction_json_round_trip():
    txn = Transaction(date="--09-21", description="transfer")
    dumped = txn.model_dump(mode="json")
    assert dumped["date"] == "--09-21"
    assert Transaction.model_validate(dumped) == txn


def test_fingerprint_unchanged_for_full_dates():
    # isoformat() matches datetime.date, so fingerprints stored before the change still match.
    a = Transaction(date=date(2026, 1, 2), description="x")
    b = Transaction(date="2026-01-02", description="x")
    assert transaction_fingerprint(a) == transaction_fingerprint(b)
    assert transaction_fingerprint(Transaction(date="--01-02", description="x")) != (
        transaction_fingerprint(a)
    )
