"""Confidence gate: apply the F4 rules and decide, per value, whether a person must review it.

Feature: F4 (see docs/design.md). Grounding and OCR confidence (rules 2-3) are in
docflow.domain.grounding; the other checks in docflow.domain.validators. This module
runs them all and collects the flags by path. Flag details never contain values.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from docflow.domain.bank_statement import REQUIRED_FIELDS, Transaction
from docflow.domain.enums import GateFlag
from docflow.domain.extraction import ExtractedValue, ExtractionResult, OcrResult, cell_path
from docflow.domain.grounding import Grounding, ground
from docflow.domain.parsing import is_empty_amount, parse_amount
from docflow.domain.row_alignment import check_row_alignment
from docflow.domain.statement_rows import to_transactions
from docflow.domain.validators import (
    ORDER_UNCLEAR,
    ReconcileResult,
    check_closing_balance,
    check_deposit_total,
    check_formats,
    check_required,
    check_rows,
    closing_row_balance,
    reconcile_running_balance,
)

_KINDS = {
    "opening_balance": "amount",
    "balance": "amount",
    "deposit_amount": "amount",
    "debit": "amount",
    "credit": "amount",
    "date": "date",
}


@dataclass(frozen=True)
class Flag:
    code: GateFlag
    detail: str


@dataclass(frozen=True)
class GateDecision:
    flags: dict[str, list[Flag]] = field(default_factory=dict)  # path -> why it needs review
    groundings: dict[str, Grounding] = field(default_factory=dict, repr=False)

    @property
    def passed(self) -> bool:
        return not self.flags

    @property
    def reasons(self) -> list[str]:
        """The distinct flag codes, in rule order."""
        found = {flag.code for flags in self.flags.values() for flag in flags}
        return [code.value for code in GateFlag if code in found]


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


def _can_ground(item: ExtractedValue, result: ExtractionResult) -> bool:
    """Rules 2-3 need a value that was read from the page."""
    if item.name == "row_type":  # inferred, not printed
        return False
    if item.name == "date" and result.rows[item.row_index].get("date_carried"):
        return False
    if _KINDS.get(item.name) == "amount":
        return not is_empty_amount(item.value)
    return not _is_blank(item.value)


def evaluate(result: ExtractionResult, ocr: OcrResult, tau_ocr: float) -> GateDecision:
    """Run rules 1-9. The document passes only if no value is flagged."""
    flags: dict[str, list[Flag]] = defaultdict(list)
    groundings: dict[str, Grounding] = {}

    for item in result.values():
        low = result.confidences.get(item.path) == "low"
        if low and low_ie_confidence_needs_review(item.path, item.value):
            flags[item.path].append(Flag(GateFlag.IE_LOW_CONFIDENCE, "IE confidence low"))
        if not _can_ground(item, result):
            continue
        location = result.locations.get(item.path)
        found = ground(_KINDS.get(item.name, "text"), item.value, location, ocr.pages)
        groundings[item.path] = found
        if found.min_confidence is not None and found.min_confidence < tau_ocr:
            flags[item.path].append(Flag(GateFlag.OCR_LOW_CONFIDENCE, "OCR confidence low"))
        if found.status == "mismatch":
            detail = "value differs from the OCR text"
            flags[item.path].append(Flag(GateFlag.GROUNDING_MISMATCH, detail))
        elif found.status != "grounded":
            detail = "no OCR words at the value's location"
            flags[item.path].append(Flag(GateFlag.NOT_GROUNDED, detail))

    for path, detail in check_row_alignment(result.rows, result.locations).items():
        flags[path].append(Flag(GateFlag.ROW_MISALIGNED, detail))
    for path, found_flags in check_values(result.fields, result.rows).flags.items():
        flags[path] += found_flags
    return GateDecision(dict(flags), groundings)


@dataclass(frozen=True)
class ValueCheck:
    flags: dict[str, list[Flag]]  # path -> what is wrong with the value
    balances_checked: int  # rows whose running balance could be checked

    @property
    def date_order_unclear(self) -> bool:
        return any(f.detail == ORDER_UNCLEAR for flags in self.flags.values() for f in flags)


def check_values(
    fields: dict, rows: list[dict], *, dayfirst: bool | None = None
) -> ValueCheck:
    """Rules 4-8: the rules that need only the values, not the page they were read from.

    Also run on the values a reviewer submits (F5), who can settle the order of numeric
    dates with `dayfirst`.
    """
    flags: dict[str, list[Flag]] = defaultdict(list)

    def add_all(code: GateFlag, problems: dict[str, str]) -> None:
        for path, detail in problems.items():
            flags[path].append(Flag(code, detail))

    transactions = to_transactions(rows, dayfirst=dayfirst)
    opening = parse_amount(fields.get("opening_balance"))
    recon = reconcile_running_balance(transactions, opening=opening)
    add_all(GateFlag.INVALID_FORMAT, check_formats(fields, rows, dayfirst=dayfirst))
    add_all(GateFlag.REQUIRED_MISSING, check_required(fields))
    add_all(GateFlag.BALANCE_MISMATCH, _balance_problems(fields, transactions, recon))
    add_all(GateFlag.DEPOSIT_TOTAL_MISMATCH, _deposit_problems(fields, transactions))
    add_all(GateFlag.ROW_STRUCTURE, check_rows(rows, newest_first=recon.newest_first))
    return ValueCheck(dict(flags), recon.checked)


def _balance_problems(
    fields: dict, rows: list[Transaction], recon: ReconcileResult
) -> dict[str, str]:
    problems = {
        cell_path(i, "balance"): _difference("expected", recon.expected[i], rows[i].balance)
        for i in recon.mismatches
    }
    closing = check_closing_balance(
        parse_amount(fields.get("balance")),
        rows,
        recon.order,
        opening=parse_amount(fields.get("opening_balance")),
    )
    if closing.ok is False:
        has_row = closing_row_balance(rows) is not None
        label = "closing row has" if has_row else "transactions end at"
        problems["balance"] = _difference(label, closing.computed, closing.printed)
    return problems


def _difference(label: str, computed: Decimal, given: Decimal) -> str:
    """For example "expected 751,548.72, difference -31,600.00" (given minus computed)."""
    return f"{label} {computed:,f}, difference {given - computed:+,f}"


def _deposit_problems(fields: dict, rows: list[Transaction]) -> dict[str, str]:
    printed = parse_amount(fields.get("deposit_amount"))
    total = check_deposit_total(printed, rows)
    if total.ok is False:
        detail = _difference("credits add up to", total.computed, total.printed)
        return {"deposit_amount": detail}
    return {}
