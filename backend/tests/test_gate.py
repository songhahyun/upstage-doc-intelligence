"""F4 gate: each rule when it fires, and each conditional rule when it is skipped."""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

import pytest

from docflow.clients.upstage_extract import parse_response as parse_extract
from docflow.clients.upstage_ocr import parse_response as parse_ocr
from docflow.domain.confidence import GateDecision, evaluate
from docflow.domain.extraction import ExtractionResult, OcrResult
from docflow.domain.grounding import Location, OcrWord
from docflow.domain.parsing import parse_amount
from docflow.domain.statement_rows import prepare_rows
from docflow.domain.validators import is_masked_account
from tests.conftest import recorded

TAU = 0.90


class Statement:
    """A consistent statement; every value has its own box with matching OCR text."""

    def __init__(self) -> None:
        self.fields = {
            "owner_name": "Jane Doe",
            "account_number": "12-345678",
            "balance": "1,300.00",
            "deposit_amount": "500.00",
            "bank_name": "Test Bank",
        }
        self.rows = [
            self.row("opening", "1 Jan 24", "Opening balance", balance="1,000.00"),
            self.row("transaction", "2 Jan 24", "Salary", credit="500.00", balance="1,500.00"),
            self.row("transaction", "3 Jan 24", "Rent", debit="200.00", balance="1,300.00"),
            self.row("closing", "31 Jan 24", "Closing balance", balance="1,300.00"),
        ]
        self.ie: dict[str, str] = {}  # path -> confidence, default "high"
        self.ocr_text: dict[str, str] = {}  # path -> what OCR read instead
        self.ocr_conf: dict[str, float] = {}
        self.unlocated: set[str] = set()

    @staticmethod
    def row(row_type, date, description, debit="", credit="", balance="") -> dict:
        return {"row_type": row_type, "date": date, "description": description,
                "debit": debit, "credit": credit, "balance": balance}

    def gate(self) -> GateDecision:
        result = ExtractionResult(dict(self.fields), prepare_rows(self.rows, parse_amount))
        words: list[OcrWord] = []
        for n, item in enumerate(result.values()):
            result.confidences[item.path] = self.ie.get(item.path, "high")
            if not item.value or item.name == "row_type" or item.path in self.unlocated:
                continue
            box = (0.1, n / 200, 0.2, n / 200 + 0.001)
            result.locations[item.path] = Location(1, (box,))
            text = self.ocr_text.get(item.path, item.value)
            if text:
                words.append(OcrWord(text, self.ocr_conf.get(item.path, 0.99), box))
        # The words are 0.005 apart; grounding pads boxes by 0.003.
        return evaluate(result, OcrResult([words]), TAU)


def codes(decision: GateDecision) -> dict[str, list[str]]:
    return {path: [f.code.value for f in flags] for path, flags in decision.flags.items()}


def check(change: Callable[[Statement], None]) -> dict[str, list[str]]:
    statement = Statement()
    change(statement)
    return codes(statement.gate())


def test_consistent_statement_passes():
    decision = Statement().gate()
    assert codes(decision) == {}
    assert decision.passed and decision.reasons == []


# --- rule 1: IE confidence ----------------------------------------------------


def test_rule_1_low_ie_confidence():
    assert check(lambda s: s.ie.update({"bank_name": "low", "transactions[1].credit": "low"})) == {
        "bank_name": ["ie_low_confidence"],
        "transactions[1].credit": ["ie_low_confidence"],
    }


def test_rule_1_ignores_low_confidence_on_an_empty_optional_value():
    def change(s):
        s.fields["bank_name"] = ""
        s.ie.update({"bank_name": "low", "transactions[1].debit": "low"})

    assert check(change) == {}


# --- rule 2: OCR confidence -----------------------------------------------------


@pytest.mark.parametrize(("confidence", "flagged"), [(0.899, True), (0.90, False)])
def test_rule_2_ocr_confidence_threshold(confidence, flagged):
    found = check(lambda s: s.ocr_conf.update({"owner_name": confidence}))
    assert found == ({"owner_name": ["ocr_low_confidence"]} if flagged else {})


# --- rule 3: grounding ------------------------------------------------------------


def test_rule_3_value_differs_from_ocr():
    assert check(lambda s: s.ocr_text.update({"owner_name": "Jane Roe"})) == {
        "owner_name": ["grounding_mismatch"]
    }


def test_rule_3_ignores_amount_formatting():
    assert check(lambda s: s.ocr_text.update({"balance": "€ 1300.00"})) == {}


def test_rule_3_value_without_location_or_ocr_words_is_reviewed():
    def change(s):
        s.unlocated.add("owner_name")
        s.ocr_text["bank_name"] = ""

    assert check(change) == {"owner_name": ["not_grounded"], "bank_name": ["not_grounded"]}


def test_rules_2_and_3_skip_a_carried_down_date():
    assert check(lambda s: s.rows[2].update(date="")) == {}


# --- rule 4: format -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("owner_name", "12345"),
        ("account_number", "n0 number"),
        ("deposit_amount", "500.00, 700.00"),
        ("deposit_amount", "-500.00"),
        ("bank_name", None),
    ],
)
def test_rule_4_field_format(path, value):
    if value is None:  # skipped: an empty value has no format
        assert check(lambda s: s.fields.update({path: ""})) == {}
    else:
        assert "invalid_format" in check(lambda s: s.fields.update({path: value}))[path]


@pytest.mark.parametrize("date", ["] 3 Jan", "31 Feb 2024", "Banking"])
def test_rule_4_unreadable_or_impossible_date(date):
    found = check(lambda s: s.rows[2].update(date=date))
    assert found == {"transactions[2].date": ["invalid_format"]}


def test_rule_4_accepts_a_negative_balance():
    def change(s):
        s.rows = [s.row("transaction", "2 Jan 24", "Fee", debit="5", balance="-5.00")]
        s.fields.update(balance="-5.00", deposit_amount="")

    assert check(change) == {}


# --- rule 5: required fields ------------------------------------------------------------


@pytest.mark.parametrize("name", ["owner_name", "account_number", "balance"])
def test_rule_5_required_field_missing(name):
    assert check(lambda s: s.fields.update({name: ""})) == {name: ["required_missing"]}


@pytest.mark.parametrize("name", ["deposit_amount", "bank_name"])
def test_rule_5_optional_field_missing_passes(name):
    assert check(lambda s: s.fields.update({name: ""})) == {}


@pytest.mark.parametrize("number", ["XXXXXXXX1284", "•••••••1234", "****1234", "xx-xx-1234", ".....1234"])
def test_rule_5_masked_account_number_counts_as_missing(number):
    assert is_masked_account(number)
    assert check(lambda s: s.fields.update(account_number=number)) == {
        "account_number": ["required_missing"]
    }


@pytest.mark.parametrize("number", ["12-345678", "GB29 NWBK 6016 1331 9268 19", "12.34.5678", "1X2345"])
def test_ordinary_account_numbers_are_not_masked(number):
    assert not is_masked_account(number)


def test_rule_5_placeholder_balance_counts_as_missing():
    assert check(lambda s: s.fields.update(balance="-")) == {"balance": ["required_missing"]}


# --- rule 6: running balance ---------------------------------------------------------------


def test_rule_6_running_balance_mismatch():
    def change(s):
        s.rows[1]["credit"], s.rows[1]["debit"] = "", "500.00"  # credit read as a debit
        s.fields["deposit_amount"] = ""

    assert check(change) == {"transactions[1].balance": ["balance_mismatch"]}


def test_rule_6_statement_balance_differs_from_last_row():
    assert check(lambda s: s.fields.update(balance="1,301.00")) == {"balance": ["balance_mismatch"]}


def test_rule_6_accepts_newest_first():
    assert check(lambda s: s.rows.__setitem__(slice(None), [s.rows[2], s.rows[1]])) == {}


def test_rule_6_is_skipped_without_row_balances():
    def change(s):
        s.rows = [s.row("transaction", "2 Jan 24", "Salary", credit="500.00")]

    assert check(change) == {}


# --- rule 7: deposit total ---------------------------------------------------------------------


def test_rule_7_deposit_total_differs_from_credits():
    # Every row balance still adds up, so only rule 7 can see this.
    assert check(lambda s: s.fields.update(deposit_amount="8,000.00")) == {
        "deposit_amount": ["deposit_total_mismatch"]
    }


@pytest.mark.parametrize(("total", "flagged"), [("500.00", True), ("0.00", False)])
def test_rule_7_no_credit_extracted(total, flagged):
    def change(s):
        s.rows = [s.row("transaction", "3 Jan 24", "Rent", debit="200.00", balance="1,300.00")]
        s.fields["deposit_amount"] = total

    assert check(change) == ({"deposit_amount": ["deposit_total_mismatch"]} if flagged else {})


def test_rule_7_is_skipped_without_a_readable_total():
    assert check(lambda s: s.fields.update(deposit_amount="")) == {}
    unreadable = check(lambda s: s.fields.update(deposit_amount="see below"))
    assert unreadable == {"deposit_amount": ["invalid_format"]}


# --- rule 8: row structure ------------------------------------------------------------------------


@pytest.mark.parametrize("index", [0, 3])
def test_rule_8_balance_row_without_a_balance(index):
    found = check(lambda s: s.rows[index].update(balance=""))
    assert found == {f"transactions[{index}].balance": ["row_structure"]}


def test_rule_8_footer_read_as_a_row():
    def change(s):
        s.rows.insert(2, s.row("transaction", "", "Page 1 of 2"))

    assert check(change) == {"transactions[2].description": ["row_structure"]}


def test_rule_8_row_after_the_closing_row():
    def change(s):
        s.rows.append(s.row("transaction", "1 Feb 24", "Late", debit="1.00"))

    assert check(change) == {"transactions[4].description": ["row_structure"]}


# --- recorded responses ------------------------------------------------------------------------------


def recorded_gate(name: str) -> GateDecision:
    extraction = parse_extract(recorded(f"extract_{name}").json())
    return evaluate(extraction, parse_ocr(recorded(f"ocr_{name}").json()), TAU)


def test_recorded_consistent_statement_passes():
    assert codes(recorded_gate("consistent")) == {}


def test_recorded_inconsistent_statement_is_reviewed():
    decision = recorded_gate("inconsistent")
    found = codes(decision)
    assert found["balance"] == ["required_missing"]
    assert found["deposit_amount"] == ["ie_low_confidence", "grounding_mismatch", "invalid_format"]
    assert found["transactions[1].credit"] == ["invalid_format"]  # "Banking"
    assert found["transactions[10].balance"] == ["row_structure"]  # closing row, no balance
    assert found["transactions[11].description"] == ["row_structure"]  # page footer
    assert decision.reasons == [
        "ie_low_confidence", "grounding_mismatch", "invalid_format", "required_missing",
        "row_structure",
    ]


def test_flag_details_never_contain_values():
    for flags in recorded_gate("inconsistent").flags.values():
        assert not any(char.isdigit() for flag in flags for char in flag.detail)


def test_parse_amount_helper():
    assert parse_amount("1,300.00") == Decimal("1300.00")
    assert parse_amount("Banking") is None


def test_newest_first_statement_with_top_row_labeled_closing_passes():
    def change(s: Statement) -> None:
        s.rows = [
            s.row("closing", "3 Jan 24", "Rent", debit="200.00", balance="1,300.00"),
            s.row("transaction", "2 Jan 24", "Salary", credit="500.00", balance="1,500.00"),
        ]

    assert check(change) == {}


def newest_first(s: Statement) -> None:
    s.rows.reverse()  # closing row at the top, opening row at the bottom


def test_newest_first_statement_with_the_closing_row_on_top_passes():
    assert check(newest_first) == {}


def test_newest_first_transaction_above_the_closing_row_is_reviewed():
    def change(s: Statement) -> None:
        newest_first(s)
        s.rows.insert(0, s.row("transaction", "1 Feb 24", "Fee", debit="100.00", balance="1,200.00"))
        s.fields["balance"] = "1,200.00"

    assert check(change) == {"transactions[0].description": ["row_structure"]}


def test_numeric_dates_are_read_in_the_statement_order():
    def dates(first: str, second: str) -> dict[str, list[str]]:
        def change(s: Statement) -> None:
            s.rows[1]["date"], s.rows[2]["date"] = first, second

        return check(change)

    assert dates("11/18/2021", "12/01/2021") == {}
    assert dates("29-Nov-2017", "02-Jan-2018") == {}
    unclear = ["invalid_format"]
    assert dates("01/05/2018", "02/05/2018") == {
        "transactions[1].date": unclear, "transactions[2].date": unclear,
    }
