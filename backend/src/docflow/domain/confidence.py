"""Match extracted fields to OCR words and compute per-field review decisions.

Feature: F4 (see docs/design.md)

TODO:
- Normalize values for grounding comparison
- Combine IE confidence, OCR confidence, grounding
"""
from __future__ import annotations

from docflow.domain.bank_statement import REQUIRED_FIELDS


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def low_ie_confidence_needs_review(path: str, value: object) -> bool:
    """Should IE confidence "low" on this value send it to review?

    Yes, unless the value is empty and the field is optional: the model is then
    unsure about something that is not printed (eval run `second`: a bank name
    that only appears as a BIC), and an empty optional value cannot be wrong in
    a way a reviewer could act on. An empty required field is reviewed anyway.
    `path` is "owner_name" or "transactions[3].credit".
    """
    if not _is_blank(value):
        return True
    return path in REQUIRED_FIELDS
