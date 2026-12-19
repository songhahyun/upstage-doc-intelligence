"""Upstage Information Extract client with location and confidence.

Feature: F3 (see docs/design.md)

Response parsing for locations is done (docs/api-notes.md §2): the tool-call
arguments mirror the schema, and each leaf is {_value, confidence, page,
coordinates, word_coordinates}. `coordinates` is the enclosing block (for a
cell, the whole table), so grounding uses `word_coordinates`.

TODO:
- extract(image, schema) -> raw body, through the shared client (F8)
"""
from __future__ import annotations

from docflow.domain.grounding import Location, box_of


def parse_locations(values: object, prefix: str = "") -> dict[str, Location]:
    """Map "owner_name" / "transactions[3].credit" to the page and word boxes read."""
    found: dict[str, Location] = {}
    if isinstance(values, dict):
        if "_value" in values and prefix:
            boxes = tuple(box_of(w) for w in values.get("word_coordinates") or [] if w)
            found[prefix] = Location(int(values.get("page") or -1), boxes)
        for name, sub in values.items():
            if not name.startswith("_") and isinstance(sub, (dict, list)):
                found |= parse_locations(sub, f"{prefix}.{name}" if prefix else name)
    elif isinstance(values, list):
        for i, sub in enumerate(values):
            found |= parse_locations(sub, f"{prefix}[{i}]")
    return found
