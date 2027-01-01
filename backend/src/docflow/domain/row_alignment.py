"""Rule 9, row alignment: the values of one transaction must be printed on the same line.

Information Extract reads each word at the right place but can put words of neighboring lines
into one row, mostly when transactions span several lines. The positions show it even when
every amount is right and the running balance adds up.
"""
from __future__ import annotations

from collections.abc import Mapping
from statistics import median
from typing import Any

from docflow.domain.extraction import cell_path
from docflow.domain.grounding import Box, Location

_AMOUNTS = ("debit", "credit", "balance")
_MIN_OVERLAP = 0.3  # of the lower of the two heights
_MIN_ROWS = 4  # with fewer rows, one odd row cannot be told from an odd layout

Span = tuple[float, float]  # top, bottom


def check_row_alignment(
    rows: list[dict[str, Any]], locations: Mapping[str, Location]
) -> dict[str, str]:
    """Problems by path. Only transaction rows: balance rows may come from a summary box.

    A description may span several lines, and its amount may be printed next to any of them or
    between them. When most rows look misaligned, the statement is laid out that way, and
    nothing is reported.
    """
    printed: dict[int, dict[str, tuple[Box, ...]]] = {}
    for i, row in enumerate(rows):
        if row.get("row_type", "transaction") != "transaction":
            continue
        found = {n: locations.get(cell_path(i, n)) for n in ("description", *_AMOUNTS)}
        cells = {n: loc.boxes for n, loc in found.items() if loc is not None and loc.boxes}
        if len({loc.page for loc in found.values() if loc is not None and loc.boxes}) == 1:
            printed[i] = cells

    slope = _slope(list(printed.values()))
    checked = 0
    misaligned: dict[int, dict[str, str]] = {}
    for i, cells in printed.items():
        spans = {name: _span(boxes, slope) for name, boxes in cells.items()}
        if len(spans) < 2:
            continue
        checked += 1
        amounts = [n for n in _AMOUNTS if n in spans]
        apart = [
            a for a in amounts if any(not _same_line(spans[a], spans[b]) for b in amounts)
        ]
        if apart:
            detail = "amounts are printed on different lines"
            misaligned[i] = {cell_path(i, name): detail for name in apart}
        elif "description" in spans and not any(
            _same_line(spans["description"], spans[a]) for a in amounts
        ):
            detail = "printed on another line than the amount"
            misaligned[i] = {cell_path(i, "description"): detail}
    if checked < _MIN_ROWS or 2 * len(misaligned) > checked:
        return {}
    return {path: detail for found in misaligned.values() for path, detail in found.items()}


def _slope(rows: list[dict[str, tuple[Box, ...]]]) -> float:
    """How far lines go down per unit to the right, on a photo that is not straight.

    Measured from each amount to the description word nearest in height; the median ignores
    the few rows that are really misaligned.
    """
    slopes = []
    for cells in rows:
        for name in _AMOUNTS:
            if name not in cells or "description" not in cells:
                continue
            x, y = _center(cells[name][0])
            dx, dy = min(
                ((x - wx, y - wy) for wx, wy in map(_center, cells["description"])),
                key=lambda d: abs(d[1]),
            )
            if abs(dx) > 0.05:
                slopes.append(dy / dx)
    return median(slopes) if slopes else 0.0


def _center(box: Box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _span(boxes: tuple[Box, ...], slope: float) -> Span:
    shifts = [slope * _center(b)[0] for b in boxes]
    return (
        min(b[1] - s for b, s in zip(boxes, shifts, strict=True)),
        max(b[3] - s for b, s in zip(boxes, shifts, strict=True)),
    )


def _same_line(a: Span, b: Span) -> bool:
    lower = min(a[1] - a[0], b[1] - b[0])
    return min(a[1], b[1]) - max(a[0], b[0]) >= _MIN_OVERLAP * lower
