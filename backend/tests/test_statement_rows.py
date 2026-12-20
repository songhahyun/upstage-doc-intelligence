from decimal import Decimal

from docflow.domain.statement_rows import prepare_rows
from docflow.evals.normalize import normalize_amount


def amount(value):
    text = normalize_amount(value)
    return Decimal(text) if text is not None else None


def row(date="", description="", debit="", credit="", balance="", **extra):
    return {"date": date, "description": description, "debit": debit, "credit": credit,
            "balance": balance, **extra}


def test_missing_dates_carry_down_from_the_transaction_row_above():
    rows = prepare_rows([
        row("", "Start balance", balance="600,201,000"),
        row("21 Sept.", "Transfer A", debit="102,000,000", balance="509,801,000"),
        row("", "Transfer B", debit="200,000.00", balance="509,601,000"),
        row("  ", "Received C", debit="30,600,421.", balance="479,000,579"),
        row("2 Oct.", "Withdrawal", debit="60.000.00", balance="478,940,579"),
    ], amount)
    assert [r["date"] for r in rows] == ["", "21 Sept.", "21 Sept.", "21 Sept.", "2 Oct."]
    assert [r.get("date_carried", False) for r in rows] == [False, False, True, True, False]


def test_balance_rows_neither_give_nor_take_a_carried_date():
    rows = prepare_rows([
        row("11 Jan 13", "Balance B/F", balance="3,000,000,000.00"),
        row("", "Received", credit="1,000,000,000.00", balance="4,000,000,000.00"),
        row("", "End balance", balance="4,000,000,000.00"),
    ], amount)
    assert [r["row_type"] for r in rows] == ["opening", "transaction", "closing"]
    assert rows[1]["date"] == "" and "date_carried" not in rows[1]
    assert rows[2]["date"] == "" and "date_carried" not in rows[2]


def test_a_row_without_amounts_takes_no_carried_date():
    rows = prepare_rows([  # eval run third: the page footer returned as a row
        row("19 Nov.", "Withdrawal", debit="8,000,000", balance="560,446,579"),
        row("", "End balance", row_type="closing"),
        row("", "Correspondence Hsbc bank plc Sort Code 20-10-53"),
    ], amount)
    assert rows[2]["row_type"] == "transaction"
    assert rows[2]["date"] == "" and "date_carried" not in rows[2]


def test_row_type_reads_the_date_cell_too():
    # HSBC sample: the "End balance" label is split across the date and description cells.
    rows = prepare_rows([row("End", "balance", debit=0, credit=0, balance=502941139)], amount)
    assert rows[0]["row_type"] == "closing"


def test_model_row_type_wins_and_money_rows_stay_transactions():
    rows = prepare_rows([
        row("", "Closing Balance", balance="10", row_type="closing"),
        row("1 Jan", "Closing balance adjustment", debit="5", balance="5"),
    ], amount)
    assert [r["row_type"] for r in rows] == ["closing", "transaction"]


def test_input_rows_are_not_modified():
    original = [row("", "Received", credit="1", balance="1")]
    prepare_rows(original, amount)
    assert "row_type" not in original[0]
