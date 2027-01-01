"""F4 rule 9: values of one transaction row that are printed on different lines."""
from __future__ import annotations

from docflow.domain.extraction import cell_path
from docflow.domain.grounding import Location
from docflow.domain.row_alignment import check_row_alignment

LINE = 0.02
X = {"description": 0.2, "debit": 0.5, "credit": 0.6, "balance": 0.7}


def check(*rows: dict, tilt: float = 0.0) -> dict[str, str]:
    """Each row gives the printed line, or lines, of its values."""
    locations = {}
    for i, row in enumerate(rows):
        for name, lines in row.items():
            if name == "row_type":
                continue
            x = X[name]
            lines = lines if isinstance(lines, tuple) else (lines,)
            tops = [n * LINE + tilt * (x + 0.02) for n in lines]
            boxes = tuple((x, top, x + 0.04, top + 0.01) for top in tops)
            locations[cell_path(i, name)] = Location(1, boxes)
    return check_row_alignment([{"row_type": "transaction", **r} for r in rows], locations)


def good(line: int) -> dict:
    return {"description": line, "debit": line, "balance": line}


GOOD = [good(n) for n in range(20, 26)]


def test_rows_on_one_line_pass_also_on_a_tilted_photo():
    assert check(*GOOD) == {}
    assert check(*GOOD, tilt=0.05) == {}  # the balance is more than a line lower than the text


def test_a_description_of_another_line_is_flagged():
    detail = "printed on another line than the amount"
    for tilt in (0.0, 0.05, -0.05):
        assert check({"description": 1, "debit": 2}, *GOOD, tilt=tilt) == {
            "transactions[0].description": detail
        }


def test_two_lines_merged_into_one_row_are_flagged():
    merged = {"description": (1, 2), "debit": 1, "credit": 2}
    assert set(check(merged, *GOOD)) == {"transactions[0].debit", "transactions[0].credit"}


def test_a_description_of_several_lines_passes_wherever_the_amount_is():
    for debit in (1, 1.5, 2, 3):
        assert check({"description": (1, 2, 3), "debit": debit}, *GOOD) == {}


def test_a_layout_that_always_prints_amounts_lower_is_not_flagged():
    assert check(*({"description": 2 * n, "debit": 2 * n + 1} for n in range(6))) == {}


def test_summary_rows_and_short_tables_are_not_checked():
    closing = {"row_type": "closing", "description": 1, "balance": 2}
    assert check(closing, *GOOD) == {}
    assert check({"description": 1, "debit": 2}, good(4)) == {}
    assert check_row_alignment([{"row_type": "transaction"}] * 5, {}) == {}
