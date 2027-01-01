"""Opening and closing rows: only those printed in the transaction table count."""
from __future__ import annotations

import json
from decimal import Decimal as D

from docflow.clients.upstage_extract import parse_response
from docflow.domain.bank_statement import Transaction
from docflow.domain.confidence import check_values
from docflow.domain.validators import check_closing_balance, reconcile_running_balance

COLUMN = {"description": 0.1, "debit": 0.5, "balance": 0.7}


def response(*rows: tuple, **fields) -> dict:
    """Rows are (row_type, description, debit, balance, y of the line, x of the balance)."""
    content, evidence = [], []
    for row_type, description, debit, balance, y, *x in rows:
        values = {"row_type": row_type, "date": "", "description": description, "debit": debit,
                  "credit": "", "balance": balance}
        content.append(values)
        leaves = {}
        for name, value in values.items():
            left = x[0] if x and name == "balance" else COLUMN.get(name, 0.1)
            box = [{"x": a, "y": b} for a in (left, left + 0.1) for b in (y, y + 0.01)]
            leaves[name] = {"_value": value, "confidence": "high", "page": 1,
                            "word_coordinates": [box] if value else []}
        evidence.append(leaves)
    arguments = json.dumps({"transactions": evidence})
    message = {"content": json.dumps({"transactions": content, **fields}),
               "tool_calls": [{"function": {"arguments": arguments}}]}
    return {"choices": [{"message": message}]}


MOVES = [("transaction", f"t{n}", "10.00", str(90 - 10 * n), 0.5 + 0.02 * n) for n in range(4)]


def types(result) -> list[str]:
    return [row["row_type"] for row in result.rows]


def test_rows_built_from_a_summary_are_dropped_with_their_evidence():
    above = ("opening", "Opening Balance", "", "100", 0.2)
    beside = ("closing", "End balance", "", "60", 0.49, 0.88)  # another box, right of the table
    result = parse_response(response(above, *MOVES, beside, opening_balance="100"))
    assert types(result) == ["transaction"] * 4
    assert result.rows[0]["description"] == "t0"
    assert result.locations["transactions[0].balance"].boxes[0][1] == 0.5  # moved up with its row
    assert "transactions[4].balance" not in result.locations


def test_rows_printed_in_the_table_stay():
    opening = ("opening", "Balance B/F", "", "100", 0.47)
    closing = ("closing", "End balance", "", "60", 0.61)
    result = parse_response(response(opening, *MOVES, closing, opening_balance=""))
    assert types(result) == ["opening", *["transaction"] * 4, "closing"]


def test_responses_from_before_the_field_keep_their_rows():
    above = ("opening", "Opening Balance", "", "100", 0.2)
    assert types(parse_response(response(above, *MOVES)))[0] == "opening"


def moves(*debits: str, start: str = "100") -> list[Transaction]:
    out, balance = [], D(start)
    for debit in debits:
        balance -= D(debit)
        out.append(Transaction(description="x", debit=D(debit), balance=balance))
    return out


def test_the_summary_opening_balance_checks_the_first_row():
    rows = moves("10", "20", "30")
    for printed, first in ((rows, 0), (list(reversed(rows)), 2)):
        good = reconcile_running_balance(printed, opening=D(100))
        assert (good.checked, good.mismatches) == (3, [])
        assert reconcile_running_balance(printed, opening=D(105)).expected == {first: D(95)}
    assert reconcile_running_balance(rows).checked == 2  # without it: from the second row on
    assert reconcile_running_balance(rows[:1], opening=D(100)).checked == 1


def test_an_opening_row_in_the_table_comes_first():
    rows = [Transaction(row_type="opening", balance=D(100)), *moves("10", "20")]
    assert reconcile_running_balance(rows, opening=D(999)).mismatches == []


def test_statement_balance_without_any_printed_running_balance():
    rows = [Transaction(debit=D(10)), Transaction(credit=D(25))]
    assert check_closing_balance(D(115), rows, opening=D(100)).ok is True
    assert check_closing_balance(D(100), rows, opening=D(100)).ok is False


def test_opening_balance_is_optional_but_must_be_an_amount():
    fields = {"owner_name": "A", "account_number": "12345", "balance": "1"}
    assert check_values(fields | {"opening_balance": ""}, []).flags == {}
    flags = check_values(fields | {"opening_balance": "see page 2"}, []).flags
    assert [f.code for f in flags["opening_balance"]] == ["invalid_format"]
