"""Parse and normalize printed values: shared by the pipeline (F3/F4) and the evals.

Rules for what a value means are in evals/LABELING.md.

Each function returns a canonical string, or None when the input has no value
or cannot be parsed. Canonical forms:

- amount: plain decimal string, e.g. "3240000000.00", "-12.5"
- date: ISO "YYYY-MM-DD", or "--MM-DD" when the year is not printed
- text: NFKC, casefolded, single spaces
- account: digits and letters only, upper case
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

from docflow.domain.partial_date import PartialDate

_AMOUNT_CHARS = re.compile(r"[^0-9.,]")
_NUMBER = re.compile(r"\d(?:[\d.,]*\d)?")
_WORD = re.compile(r"[A-Za-z]{4,}")  # currency codes and CR/DR are shorter
_EMPTY_MARKERS = frozenset({"-", "–", "—", "n/a", "na", "nil", "none", "null"})
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
# "11/18/2021", "01-12-21"; "10/05" without a year (not with a dot: that is an amount).
_NUMERIC_DATE = re.compile(r"(\d{1,2})(?:[-/.](\d{1,2})[-/.](\d{4}|\d{2})|[-/](\d{1,2}))")
_WEEKDAY = re.compile(r"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+")
_TIME = re.compile(r",?\s+\d{1,2}:\d{2}(:\d{2})?(\s*[ap]m)?$")
_HONORIFICS = re.compile(r"^(mr|mrs|ms|miss|dr|prof|sir|madam)\.?\s+", re.IGNORECASE)


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def normalize_amount(value: object) -> str | None:
    """Parse a printed amount into a canonical decimal string.

    Handles currency symbols, thousands separators of either kind
    ("3,000,000.00", "3.240.000.000.00", "502.941.139"), a stray trailing
    separator ("30,600,421."), tax markers ("71.00(S)"), space-grouped
    thousands ("3 000 000"), and negatives written as "-12" or "(12)".

    Returns None for text that is not one amount: several amounts joined
    ("€90,000,000, €510,201,000"; "560,446,579 502,941,139", where the space
    cannot be a thousands separator because the number is already grouped by
    ","), or words ("Banking"). Use is_empty_amount
    to tell a blank cell from such text.
    """
    if _is_blank(value):
        return None
    if isinstance(value, (int, float, Decimal)):
        return format(Decimal(str(value)), "f")
    text = str(value).strip()
    text = re.sub(r"\([A-Za-z]{1,3}\)\s*$", "", text).strip()  # "71.00(S)"
    if re.search(r"[.,]\d{3}\s+\d", text):  # "560,446,579 502,941,139": already grouped
        return None
    text = re.sub(r"(?<=\d) (?=\d{3}\b)", "", text)  # "3 000 000"
    if _WORD.search(text) or len(_NUMBER.findall(text)) != 1:
        return None
    negative = text.startswith("-") or (text.startswith("(") and text.endswith(")"))
    digits = _AMOUNT_CHARS.sub("", text).strip(".,")
    if not digits or not any(c.isdigit() for c in digits):
        return None
    last_sep = max(digits.rfind("."), digits.rfind(","))
    if last_sep == -1:
        number = digits
    else:
        tail = digits[last_sep + 1 :]
        head = re.sub(r"[.,]", "", digits[:last_sep])
        # A last group of exactly three digits is a thousands group ("502.941.139");
        # anything else after the last separator is the fraction ("3.240.000.000.00").
        number = head + tail if len(tail) == 3 else f"{head}.{tail}"
    try:
        amount = Decimal(number)
    except InvalidOperation:
        return None
    return format(-amount if negative else amount, "f")


def parse_amount(value: object) -> Decimal | None:
    text = normalize_amount(value)
    return Decimal(text) if text is not None else None


def is_empty_amount(value: object) -> bool:
    """A blank cell, or a placeholder printed in one ("-", "n/a")."""
    return _is_blank(value) or str(value).strip().lower() in _EMPTY_MARKERS


def amounts_equal(a: object, b: object) -> bool:
    """Equal amounts, or both empty. Text that is not an amount never matches."""
    empty_a, empty_b = is_empty_amount(a), is_empty_amount(b)
    if empty_a or empty_b:
        return empty_a and empty_b
    na, nb = normalize_amount(a), normalize_amount(b)
    if na is None or nb is None:
        return False
    return Decimal(na) == Decimal(nb)


def _year(text: str) -> int:
    year = int(text)
    if len(text) == 2:
        year += 2000 if year < 70 else 1900
    return year


def _iso(year: int | None, month: int, day: int) -> str | None:
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}" if year else f"--{month:02d}-{day:02d}"


def normalize_date(value: object, *, dayfirst: bool = True) -> str | None:
    """Parse a printed date. Numeric d/m order follows `dayfirst` (see detect_dayfirst)."""
    if _is_blank(value):
        return None
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", _date_text(value))

    if re.fullmatch(r"--\d{2}-\d{2}", text):
        return text
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if m:
        return _iso(int(m[1]), int(m[2]), int(m[3]))
    numeric = _numeric_date(text)
    if numeric:
        first, second, year = numeric
        day, month = (first, second) if dayfirst else (second, first)
        return _iso(year, month, day)

    # Day and month name in either order, optional year: "11 jan 13", "08 may13",
    # "1 sept.", "august 26 , 1994", "07 february 2014", "29-nov-2017", "16/mar/2017".
    m = re.fullmatch(r"(\d{1,2})[\s/-]*([a-z]+)\.?[\s,/-]*(\d{2}|\d{4})?\.?", text)
    if m:
        day, month_name, year = int(m[1]), m[2], m[3]
    else:
        # The year needs a separator here: "jan 2018" is not 20 January 2018.
        m = re.fullmatch(r"([a-z]+)\.?[\s/-]*(\d{1,2})(?:[\s,/-]+(\d{2}|\d{4}))?\.?", text)
        if not m:
            return None
        month_name, day, year = m[1], int(m[2]), m[3]
    month = _MONTHS.get(month_name[:3])
    if month is None:
        return None
    return _iso(_year(year) if year else None, month, day)


def _date_text(value: object) -> str:
    """Lower case, single spaces, without a weekday or a time of day."""
    text = re.sub(r"\s+", " ", str(value).strip().lower())
    return _TIME.sub("", _WEEKDAY.sub("", text))


def _numeric_date(text: str) -> tuple[int, int, int | None] | None:
    """(first number, second number, year) of "11/18/2021" or "10/05"."""
    m = _NUMERIC_DATE.fullmatch(text)
    if not m:
        return None
    return int(m[1]), int(m[2] or m[4]), _year(m[3]) if m[3] else None


def has_ambiguous_order(value: object) -> bool:
    """Would "day first" and "month first" read this as two different dates?"""
    numeric = None if _is_blank(value) else _numeric_date(_date_text(value))
    return numeric is not None and numeric[0] != numeric[1] and max(numeric[:2]) <= 12


def detect_dayfirst(values: Iterable[object]) -> bool | None:
    """Is the day printed before the month in this statement? None: cannot tell.

    All numeric dates of one statement use the same order, so together they can settle
    what one alone cannot ("12/01/2021"):

    1. a number above 12 can only be a day ("11/18/2021"); a misread date can
       contradict the others, so the majority decides;
    2. otherwise the order in which the table is sorted by date, if only one is. Dates
       without a year are not used here: December to January looks unsorted.
    """
    dates = [d for v in values if not _is_blank(v) and (d := _numeric_date(_date_text(v)))]
    day_first = sum(a > 12 >= b for a, b, _ in dates)
    month_first = sum(b > 12 >= a for a, b, _ in dates)
    if day_first != month_first:
        return day_first > month_first
    if day_first or any(year is None for *_, year in dates):
        return None
    as_day_first = _is_sorted([(y, b, a) for a, b, y in dates])
    as_month_first = _is_sorted([(y, a, b) for a, b, y in dates])
    return as_day_first if as_day_first != as_month_first else None


def _is_sorted(keys: list) -> bool:
    return keys == sorted(keys) or keys == sorted(keys, reverse=True)


def parse_date(value: object, *, dayfirst: bool | None = True) -> PartialDate | None:
    """The printed date, or None when unreadable or not in the calendar ("31 Feb").

    With `dayfirst=None` (order unknown) a date that depends on the order is None too.
    """
    if dayfirst is None and has_ambiguous_order(value):
        return None
    text = normalize_date(value, dayfirst=dayfirst is not False)
    try:
        return PartialDate.parse(text) if text else None
    except ValueError:
        return None


def normalize_text(value: object) -> str | None:
    if _is_blank(value):
        return None
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    text = re.sub(r"\s*([-/,.:])\s*", r"\1", text)  # "al - farsi" == "al-farsi"
    text = re.sub(r"\s+", " ", text).strip()
    # Trailing punctuation carries no meaning ("BANK PLC." == "BANK PLC"); inner
    # punctuation does ("Barclays, Four Oaks" != "Barclays. Four Oaks").
    return text.rstrip(".,;:").strip() or None


def normalize_name(value: object) -> str | None:
    if _is_blank(value):
        return None
    # Strip the honorific before normalize_text joins "mr. x" into "mr.x".
    return normalize_text(_HONORIFICS.sub("", str(value).strip()))


def normalize_account(value: object) -> str | None:
    if _is_blank(value):
        return None
    cleaned = re.sub(r"[^0-9A-Za-z]", "", str(value)).upper()
    return cleaned or None


def similarity(a: str | None, b: str | None) -> float:
    """1 - normalized Levenshtein distance (the per-item score behind ANLS)."""
    if a is None or b is None:
        return 1.0 if a is b else 0.0
    if a == b:
        return 1.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return 1.0 - prev[-1] / max(len(a), len(b))
