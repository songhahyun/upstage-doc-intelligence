from datetime import date
from decimal import Decimal as D

from docflow.domain.bank_statement import Transaction
from docflow.domain.validators import (
    ReconcileResult,
    check_formats,
    check_required,
    check_rows,
    reconcile_running_balance,
)


def rows():
    return [
        Transaction(date=date(2026, 1, 1), description="opening", balance=D(1000)),
        Transaction(date=date(2026, 1, 2), description="salary", credit=D(500), balance=D(1500)),
        Transaction(date=date(2026, 1, 3), description="rent", debit=D(200), balance=D(1300)),
        Transaction(date=date(2026, 1, 4), description="coffee", debit=D(100), balance=D(1200)),
    ]


def test_consistent_rows_as_printed():
    res = reconcile_running_balance(rows())
    assert res.order == "as_printed"
    assert res.mismatches == []
    assert res.checked == 3


def test_newest_first_is_detected():
    res = reconcile_running_balance(list(reversed(rows())))
    assert res.order == "reversed"
    assert res.mismatches == []


def test_corrupted_balance_is_flagged():
    data = rows()
    data[2] = data[2].model_copy(update={"balance": D(1350)})
    res = reconcile_running_balance(data)
    assert res.order == "as_printed"
    assert 2 in res.mismatches
    assert res.expected[2] == D(1300)


def test_too_few_rows_are_unchecked():
    assert reconcile_running_balance(rows()[:1]).order == "unchecked"


def test_deposit_total_matches_credit_sum():
    from docflow.domain.validators import check_deposit_total

    assert check_deposit_total(D(500), rows()).ok is True
    res = check_deposit_total(D(90), rows())
    assert res.ok is False and res.computed == D(500)
    assert check_deposit_total(None, rows()).ok is None
    no_credits = [r.model_copy(update={"credit": None}) for r in rows()]
    # A total above 0 without any credit: the credits were missed (F4 rule 7).
    assert check_deposit_total(D(1), no_credits).ok is False
    assert check_deposit_total(D(0), no_credits).ok is True
    assert check_deposit_total(None, no_credits).ok is None


def test_closing_balance_uses_chronological_last_row():
    from docflow.domain.validators import check_closing_balance

    assert check_closing_balance(D(1200), rows()).ok is True
    assert check_closing_balance(D(1000), rows()).ok is False
    newest_first = list(reversed(rows()))
    assert check_closing_balance(D(1200), newest_first, order="reversed").ok is True
    assert check_closing_balance(None, rows()).ok is None


def _statement(closing_balance=D(1200)):
    return [
        Transaction(description="Balance B/F", balance=D(1000), row_type="opening"),
        Transaction(description="salary", credit=D(500), balance=D(1500)),
        Transaction(description="rent", debit=D(300), balance=D(1200)),
        Transaction(description="Closing Balance", balance=closing_balance, row_type="closing"),
    ]


def test_opening_row_seeds_and_closing_row_is_checked():
    assert reconcile_running_balance(_statement()).mismatches == []
    res = reconcile_running_balance(_statement(closing_balance=D(9999)))
    assert res.mismatches == [3]  # the closing row disagrees with the last movement


def test_newest_first_statement_with_summary_rows():
    res = reconcile_running_balance(list(reversed(_statement())))
    assert res.order == "reversed" and res.mismatches == []


def test_expected_balance_on_a_newest_first_statement():
    res = reconcile_running_balance(list(reversed(_statement(closing_balance=D(9999)))))
    assert res.order == "reversed" and res.expected == {0: D(1200)}


def _daily():
    """Balances are printed on the last row of a day only, and not on the last rows at all."""
    return [
        Transaction(description="Balance B/F", balance=D("603.84"), row_type="opening"),
        Transaction(description="a", debit=D("179.99")),
        Transaction(description="b", debit=D("1.76")),
        Transaction(description="c", debit=D("6.81"), balance=D("415.28")),
        Transaction(description="d", credit=D("100.00"), balance=D("515.28")),
        Transaction(description="e", debit=D("1.66")),
    ]


def test_amounts_without_a_balance_are_carried_to_the_next_one():
    for statement in (_daily(), list(reversed(_daily()))):
        res = reconcile_running_balance(statement)
        assert (res.checked, res.mismatches) == (2, [])
    wrong = _daily()
    wrong[2] = wrong[2].model_copy(update={"debit": D("7.76")})  # misread, on a row without one
    assert reconcile_running_balance(wrong).expected == {3: D("409.28")}


def test_statement_balance_equal_to_the_closing_row_is_not_flagged():
    from docflow.domain.validators import check_closing_balance

    # Page 1 of 4: the end balance includes transactions that are not on this page. The closing
    # row is flagged, the statement balance that repeats it is not.
    rows = [*_daily(), Transaction(balance=D("1164.53"), row_type="closing")]
    assert reconcile_running_balance(rows).expected == {6: D("513.62")}
    assert check_closing_balance(D("1164.53"), rows).ok is True
    res = check_closing_balance(D("1146.53"), rows)
    assert res.ok is False and res.computed == D("1164.53")


def test_statement_balance_includes_last_rows_without_a_balance():
    from docflow.domain.validators import check_closing_balance

    assert check_closing_balance(D("513.62"), _daily()).ok is True
    newest_first = list(reversed(_daily()))
    assert check_closing_balance(D("513.62"), newest_first, order="reversed").ok is True
    assert check_closing_balance(D("515.28"), _daily()).ok is False
    # No balance to start from: nothing to compare with.
    assert check_closing_balance(D(1), [Transaction(description="a", debit=D(5))]).ok is None


def test_rows_read_one_line_off_or_merged_are_flagged():
    def row(description="x", debit="", credit="", balance=""):
        return {"row_type": "transaction", "description": description, "debit": debit,
                "credit": credit, "balance": balance}

    rows = [row(debit="72.00"), row("", debit="103.00"), row(debit="2.21", credit="600.00")]
    assert check_rows(rows) == {
        "transactions[1].description": "amount without a description",
        "transactions[2].debit": "both a debit and a credit",
        "transactions[2].credit": "both a debit and a credit",
    }
    assert check_rows([row(debit="5.00", credit="0.00"), row(credit="5.00", debit="-")]) == {}
    assert check_rows([row("", debit="5.00"), row("", credit="5.00")]) == {}  # no such column


def test_totals_ignore_summary_rows():
    from docflow.domain.validators import check_closing_balance, check_deposit_total

    rows = _statement(closing_balance=D(9999))
    assert check_deposit_total(D(500), rows).ok is True
    # The statement balance is compared with the last movement, not the closing row.
    assert check_closing_balance(D(1200), rows).ok is True


def test_infer_row_type():
    from docflow.domain.bank_statement import infer_row_type

    assert infer_row_type("closing", "Service charge", True) == "transaction"  # money moved
    assert infer_row_type("transaction", "Opening balance", False) == "opening"  # known label
    assert infer_row_type("opening", "BRIGHT FORWARD", False) == "opening"  # the model knows
    assert infer_row_type(" Closing ", "Balance Received Forward", False) == "closing"
    assert infer_row_type("", "Balance B/F", False) == "opening"
    assert infer_row_type(None, "Start balance", False) == "opening"
    assert infer_row_type("summary", "End balance", False) == "closing"
    assert infer_row_type("", "Closing Balance", True) == "transaction"  # money moved
    assert infer_row_type("", "Payment to NatWest", False) == "transaction"


# --- rules 4 and 5 (eval run `second`) ---

def test_required_fields_missing():
    fields = {"owner_name": "A Person", "account_number": "12345678", "balance": " "}
    assert check_required(fields) == {"balance": "required field missing"}


def test_formats_catch_text_and_joined_amounts():
    fields = {"deposit_amount": "€90,000,000, €510,201,000, €8,000,000", "balance": "-12.00"}
    rows = [
        {"row_type": "transaction", "date": "] 19 Sept", "credit": "Banking"},
        {"row_type": "transaction", "date": "20 Sept", "debit": "-5.00", "credit": ""},
    ]
    assert check_formats(fields, rows) == {
        "deposit_amount": "not one readable amount",
        "transactions[0].credit": "not one readable amount",
        "transactions[0].date": "date not readable",
        "transactions[1].debit": "negative amount",
    }


def test_formats_skip_balance_row_labels_and_carried_dates():
    rows = [
        {"row_type": "opening", "date": "Balance B/F", "balance": "1,000.00"},
        {"row_type": "transaction", "date": "--09-21", "date_carried": True, "credit": "5"},
        {"row_type": "closing", "date": "End", "balance": "1,005.00"},
    ]
    assert check_formats({}, rows) == {}


def test_account_number_format():
    assert check_formats({"account_number": "12-34-56 00001234"}, []) == {}
    assert check_formats({"account_number": "see overleaf"}, []) == {
        "account_number": "account number format"
    }


def test_rows_missing_what_their_type_needs():
    rows = [  # eval run third, the bottom of the HSBC statement
        {"row_type": "opening", "description": "Start balance", "balance": "600,201,000"},
        {"row_type": "transaction", "date": "19 Nov.", "description": "Rent", "debit": "8,000,000",
         "balance": "560,446,579 502,941,139"},
        {"row_type": "closing", "description": "End balance", "balance": ""},
        {"row_type": "transaction", "description": "Correspondence Hsbc bank plc"},
        {"row_type": "transaction", "date": "20 Nov.", "debit": "1.00", "balance": "2.00"},
    ]
    assert check_rows(rows) == {
        "transactions[2].balance": "closing row without a balance",
        "transactions[3].description": "row without any amount",
        "transactions[4].description": "row after the closing row",
    }
    assert check_formats({}, rows[1:2]) == {"transactions[0].balance": "not one readable amount"}


def test_rows_of_a_complete_table_pass():
    rows = [
        {"row_type": "opening", "balance": "1,000.00"},
        {"row_type": "transaction", "date": "2 Jan", "credit": "5", "balance": "1,005.00"},
        {"row_type": "closing", "balance": "1,005.00"},
    ]
    assert check_rows(rows) == {}


def test_row_on_the_wrong_side_of_the_closing_row():
    tx = {"row_type": "transaction", "debit": "1"}
    closing = {"row_type": "closing", "balance": "5"}
    rows = [tx, closing, tx]
    assert check_rows(rows) == {"transactions[2].description": "row after the closing row"}
    assert check_rows(rows, newest_first=True) == {
        "transactions[0].description": "row above the closing row"
    }


def test_newest_first_needs_most_balances_to_add_up():
    assert ReconcileResult("reversed", 10, [3]).newest_first
    assert not ReconcileResult("reversed", 18, list(range(17))).newest_first  # a guess
    assert not ReconcileResult("as_printed", 10, []).newest_first
    assert not ReconcileResult("unchecked", 0, []).newest_first
