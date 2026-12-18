"""A calendar date whose year may be missing, as printed on some statements.

Statements often print "1 Sept." without a year. `datetime.date` cannot hold
that, and guessing a year silently would invent data, so the year stays None
until something (for example the statement period) resolves it.

Text form follows ISO 8601:2000 / XML Schema gMonthDay: "2013-01-11", "--09-21".
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import GetCoreSchemaHandler
from pydantic_core import core_schema

_ISO = re.compile(r"^(?:(\d{4})|-)-(\d{2})-(\d{2})$")


@dataclass(frozen=True)
class PartialDate:
    year: int | None
    month: int
    day: int

    def __post_init__(self) -> None:
        if not 1 <= self.month <= 12:
            raise ValueError(f"month out of range: {self.month}")
        # Without a year, allow Feb 29 (it exists in some year).
        last_day = calendar.monthrange(self.year or 2000, self.month)[1]
        if not 1 <= self.day <= last_day:
            raise ValueError(f"day out of range: {self.day}")
        if self.year is not None and not 1 <= self.year <= 9999:
            raise ValueError(f"year out of range: {self.year}")

    @classmethod
    def parse(cls, text: str) -> PartialDate:
        """Parse "YYYY-MM-DD" or "--MM-DD"."""
        m = _ISO.match(text.strip())
        if not m:
            raise ValueError(f"expected YYYY-MM-DD or --MM-DD, got {text!r}")
        return cls(int(m[1]) if m[1] else None, int(m[2]), int(m[3]))

    @classmethod
    def from_date(cls, value: date) -> PartialDate:
        return cls(value.year, value.month, value.day)

    @property
    def has_year(self) -> bool:
        return self.year is not None

    def to_date(self) -> date | None:
        """The full date, or None when the year is unknown."""
        return date(self.year, self.month, self.day) if self.year is not None else None

    def with_year(self, year: int) -> PartialDate:
        return PartialDate(year, self.month, self.day)

    def isoformat(self) -> str:
        if self.year is None:
            return f"--{self.month:02d}-{self.day:02d}"
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"

    def __str__(self) -> str:
        return self.isoformat()

    @classmethod
    def _coerce(cls, value: Any) -> PartialDate:
        if isinstance(value, PartialDate):
            return value
        if isinstance(value, date):  # also covers datetime
            return cls.from_date(value)
        if isinstance(value, str):
            return cls.parse(value)
        raise ValueError(f"cannot read a date from {type(value).__name__}")

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        # Accepts PartialDate, date/datetime, or the text form; dumps the text form.
        return core_schema.no_info_plain_validator_function(
            cls._coerce,
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda v: v.isoformat(), when_used="json"
            ),
        )
