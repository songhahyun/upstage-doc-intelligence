"""Opening and closing rows that Information Extract built from a printed summary.

The schema asks only for rows that are printed in the transaction table. The model can still
turn an "End balance" in a summary box into a row, so the position decides.
"""
from __future__ import annotations

from collections.abc import Mapping
from itertools import pairwise
from statistics import median
from typing import Any

from docflow.domain.extraction import cell_path
from docflow.domain.grounding import Box, Location

_MAX_GAP = 4  # in lines of the table; balance rows are often set off by some space
_COLUMN_MARGIN = 0.02  # of the page width


def rows_outside_table(
    rows: list[dict[str, Any]], locations: Mapping[str, Location]
) -> set[int]:
    """Indexes of opening and closing rows that are printed outside the transaction table.

    A row is outside when its balance is not in the balance column, or is far above or below
    the other rows. Rows without a located balance are kept: nothing shows where they are.
    """

    def boxes(i: int, *names: str) -> list[Box]:
        found = (locations.get(cell_path(i, name)) for name in names)
        return [b for loc in found if loc is not None for b in loc.boxes]

    movements = [i for i, row in enumerate(rows) if row.get("row_type") == "transaction"]
    lines = sorted(
        (min(b[1] for b in cells), max(b[3] for b in cells))
        for i in movements
        if (cells := boxes(i, "debit", "credit", "balance"))
    )
    column = [b for i in movements for b in boxes(i, "balance")]
    if len(lines) < 2:
        return set()
    pitch = median(b[0] - a[0] for a, b in pairwise(lines))
    pitch = max(pitch, median(bottom - top for top, bottom in lines))
    top, bottom = lines[0][0], max(line[1] for line in lines)

    outside = set()
    for i, row in enumerate(rows):
        own = boxes(i, "balance")
        if row.get("row_type") not in ("opening", "closing") or not own:
            continue
        gap = max(top - max(b[3] for b in own), min(b[1] for b in own) - bottom)
        in_column = not column or (
            max(b[2] for b in own) >= min(b[0] for b in column) - _COLUMN_MARGIN
            and min(b[0] for b in own) <= max(b[2] for b in column) + _COLUMN_MARGIN
        )
        if gap > _MAX_GAP * pitch or not in_column:
            outside.add(i)
    return outside
