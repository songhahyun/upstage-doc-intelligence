"""Extraction review step (F5): check and save the values a reviewer submits.

Unmasked values are read from and written to the temporary blob store only. The database
keeps the masked display values.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from docflow.clients.upstage_extract import ExtractError, parse_response
from docflow.domain.confidence import ValueCheck, check_values
from docflow.domain.enums import GateFlag
from docflow.domain.extraction import ROW_FIELDS, STATEMENT_FIELDS, ExtractionResult
from docflow.domain.statement_rows import carry_dates
from docflow.storage.blob_store import BlobStore, confirmed_key, extraction_key
from docflow.storage.models import Document, utcnow
from docflow.storage.repositories import extracted_fields_repo
from docflow.storage.repositories.extracted_fields_repo import ReviewedValue

# Only these stop a confirmation. The other rules can fail on a correct reading: some
# statements print balances that do not add up.
BLOCKING = frozenset({GateFlag.INVALID_FORMAT})


class InvalidRows(Exception):
    """A submitted row refers to an extracted row that does not exist."""


@dataclass(frozen=True)
class SubmittedValues:
    fields: dict[str, str] = field(repr=False)
    rows: list[dict[str, Any]] = field(repr=False)  # ROW_FIELDS plus `source_row`
    dayfirst: bool | None = None  # the reviewer's answer when the order of dates is unclear


@dataclass(frozen=True)
class Review:
    fields: dict[str, str] = field(repr=False)
    rows: list[dict[str, Any]] = field(repr=False)
    dayfirst: bool | None
    check: ValueCheck
    changes: list[ReviewedValue] = field(repr=False)

    @property
    def blocked(self) -> bool:
        return any(f.code in BLOCKING for flags in self.check.flags.values() for f in flags)


def can_discard(doc: Document) -> bool:
    return doc.duplicate_kind == "content_full"


def load_extraction(doc: Document, blobs: BlobStore) -> ExtractionResult | None:
    """The unmasked values as extracted, or None when they are no longer available."""
    data = blobs.get(extraction_key(doc.id)) if doc.blobs_available else None
    if data is None:
        return None
    try:
        return parse_response(json.loads(data)["extract"])
    except (ExtractError, KeyError, ValueError):
        return None


def printed_cell(row: dict[str, Any], name: str) -> str:
    """The extracted cell, without a date that was copied from the row above."""
    return "" if name == "date" and row.get("date_carried") else row.get(name, "")


def review(extracted: ExtractionResult, submitted: SubmittedValues) -> Review:
    """Check submitted values and compare them with the extracted ones."""
    fields = {name: submitted.fields[name].strip() for name in STATEMENT_FIELDS}
    sources = [row["source_row"] for row in submitted.rows]
    if any(s is not None and not 0 <= s < len(extracted.rows) for s in sources):
        raise InvalidRows("source_row is not an extracted row.")
    typed = [{name: row[name].strip() for name in ROW_FIELDS} for row in submitted.rows]
    rows = carry_dates(typed)

    changes = [
        ReviewedValue(name, None, value != extracted.fields[name].strip(), value)
        for name, value in fields.items()
    ]
    added = len(extracted.rows)
    for source, entered, final in zip(sources, typed, rows, strict=True):
        original = extracted.rows[source] if source is not None else {}
        index = source
        if index is None:
            index, added = added, added + 1
        changes += [
            ReviewedValue(
                name, index, entered[name] != printed_cell(original, name).strip(), final[name]
            )
            for name in ROW_FIELDS
        ]
    for index in sorted(set(range(len(extracted.rows))) - set(sources)):  # removed rows
        original = extracted.rows[index]
        changes += [
            ReviewedValue(name, index, bool(printed_cell(original, name).strip()), "")
            for name in ROW_FIELDS
        ]
    dayfirst = submitted.dayfirst
    check = check_values(fields, rows, dayfirst=dayfirst)
    return Review(fields, rows, dayfirst, check, changes)


def save(session: Session, document_id: str, result: Review, *, blobs: BlobStore) -> None:
    """Keep the confirmed values for persistence (F7). Does not commit."""
    extracted_fields_repo.apply_review(session, document_id, result.changes, reviewed_at=utcnow())
    values = {"fields": result.fields, "rows": result.rows, "dayfirst": result.dayfirst}
    confirmed = json.dumps(values, ensure_ascii=False)
    blobs.put(confirmed_key(document_id), confirmed.encode("utf-8"))
