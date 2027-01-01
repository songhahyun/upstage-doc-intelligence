from decimal import Decimal

import pytest

from docflow.domain.parsing import (
    amounts_equal,
    detect_dayfirst,
    normalize_account,
    normalize_amount,
    normalize_date,
    normalize_name,
    normalize_text,
    parse_date,
    similarity,
)


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("€ 3,000,000,000.00", "3000000000.00"),
        ("3.240.000.000.00", "3240000000.00"),  # dots as thousands separators
        ("502.941.139", "502941139"),
        ("60.000.00", "60000.00"),  # HSBC sample: two trailing digits are the fraction
        ("30,600,421.", "30600421"),  # stray trailing separator
        ("71.00(S)", "71.00"),  # tax marker on a receipt
        ("$ 5,000", "5000"),
        ("1.234,56", "1234.56"),
        ("-12.50", "-12.50"),
        ("(12.50)", "-12.50"),
        (1995000000, "1995000000"),
        (12.5, "12.5"),
    ],
)
def test_normalize_amount(printed, expected):
    assert Decimal(normalize_amount(printed)) == Decimal(expected)


@pytest.mark.parametrize("value", [None, "", "  ", "n/a", "-"])
def test_normalize_amount_empty(value):
    assert normalize_amount(value) is None


def test_amounts_equal_ignores_format_and_scale():
    assert amounts_equal("3,100,000,000.00", 3100000000)
    assert amounts_equal(None, "")
    assert not amounts_equal("100", None)


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("11 Jan 13", "2013-01-11"),
        ("08 May13", "2013-05-08"),
        ("13 Sept 13", "2013-09-13"),
        ("07th February 2014", "2014-02-07"),
        ("August 26 , 1994", "1994-08-26"),
        ("2018-01-05", "2018-01-05"),
        ("03/07/1978", "1978-07-03"),
        ("1 Sept.", "--09-01"),
        ("--09-01", "--09-01"),
        ("29-Nov-2017", "2017-11-29"),
        ("01-JAN-2018", "2018-01-01"),
        ("16/Mar/2017", "2017-03-16"),
        ("10/05", "--05-10"),
        ("Saturday, August 04, 2018 4:10 AM", "2018-08-04"),
        ("07-Mav-2018", None),  # misread month
        ("Jan 2018", None),  # not 20 January 2018
        ("12.50", None),  # an amount
    ],
)
def test_normalize_date(printed, expected):
    assert normalize_date(printed) == expected


def test_normalize_date_monthfirst_and_garbage():
    assert normalize_date("03/07/1978", dayfirst=False) == "1978-03-07"
    assert normalize_date("Balance B/F") is None
    assert normalize_date("31/02/2020") == "2020-02-31" or normalize_date("31/02/2020") is None


def test_text_and_name():
    assert normalize_text("AL - FARSI ") == normalize_text("al-farsi")
    assert normalize_name("Mr. Nikolaou Iakovos") == "nikolaou iakovos"
    assert normalize_account("IDLGB225278 / 00990274") == "IDLGB22527800990274"


def test_similarity():
    assert similarity("iakovos", "iakovos") == 1.0
    assert similarity("iakovos", "lakovos") == pytest.approx(1 - 1 / 7)
    assert similarity(None, None) == 1.0
    assert similarity("a", None) == 0.0


def test_trailing_punctuation_is_ignored_inner_is_kept():
    assert normalize_text("HSBC INVESTMENT BANK PLC.") == normalize_text("HSBC Investment Bank PLC")
    assert normalize_text("Drawn on Cho No. 448960") == "drawn on cho no.448960"
    assert normalize_text("Barclays. Four Oaks") != normalize_text("Barclays, Four Oaks")
    assert normalize_text(" . ") is None


@pytest.mark.parametrize(
    "text",
    [
        "€90,000,000, €510,201,000, €8,000,000",  # eval run second: summary totals joined
        "Banking",  # eval run second: Details column text in a credit cell
        "On-line Banking 2",
        "1,000 2,000",
        "560,446,579 502,941,139",  # eval run third: End balance attached to the row above
    ],
)
def test_normalize_amount_rejects_text_that_is_not_one_amount(text):
    assert normalize_amount(text) is None


def test_normalize_amount_keeps_short_codes_and_space_groups():
    assert normalize_amount("EUR 1,234.50") == "1234.50"
    assert normalize_amount("RM 71.00") == "71.00"
    assert normalize_amount("3 000 000") == "3000000"
    assert normalize_amount("3 000 000,00") == "3000000.00"


def test_amounts_equal_tells_empty_from_unparseable():
    assert amounts_equal("", None) and amounts_equal("-", "") and amounts_equal("n/a", None)
    assert not amounts_equal(None, "Banking")  # text in an empty cell is an error
    assert not amounts_equal("90000000", "€90,000,000, €510,201,000")
    assert not amounts_equal("Banking", "Banking")
    assert amounts_equal("€ 90,000,000", "90000000")


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        (["11/18/2021", "12/01/2021"], False),  # 18 can only be a day
        (["03/03/21", "26/03/21"], True),
        (["10/05", "10/17"], False),
        (["11/18/2021", "11/19/2021", "21/12/2021"], False),  # one misread date
        (["11/18/2021", "18/11/2021"], None),  # contradiction
        (["11/02/2021", "12/01/2021", "12/03/2021"], False),  # sorted only as month first
        (["12/03/2021", "12/01/2021", "11/02/2021"], False),  # newest first
        (["03/05/2018", "02/05/2018", "01/05/2018"], None),  # sorted either way
        (["12/01", "12/03", "01/05"], None),  # no year: may run from December to January
        (["12/01/2021"], None),
        (["1 Jan 24", "", None, "Balance B/F"], None),
    ],
)
def test_detect_dayfirst(dates, expected):
    assert detect_dayfirst(dates) is expected


def test_parse_date_with_unknown_order():
    assert parse_date("12/01/2021", dayfirst=None) is None
    assert str(parse_date("12/12/2021", dayfirst=None)) == "2021-12-12"  # same either way
    assert str(parse_date("12 Jan 2021", dayfirst=None)) == "2021-01-12"
    assert str(parse_date("12/01/2021", dayfirst=False)) == "2021-12-01"
