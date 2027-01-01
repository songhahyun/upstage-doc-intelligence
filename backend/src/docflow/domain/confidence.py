"""Confidence gate: apply the F4 rules and decide, per value, whether a person must review it.

Feature: F4 (see docs/design.md). Grounding and OCR confidence (rules 2-3) are in
docflow.domain.grounding; the other checks in docflow.domain.validators. This module
runs them all and collects the flags by path. Flag details never contain values.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from docflow.domain.bank_statement import REQUIRED_FIELDS
from docflow.domain.enums import GateFlag
from docflow.domain.extraction import ExtractedValue, ExtractionResult, OcrResult, cell_path
from docflow.domain.grounding import Grounding, ground
from docflow.domain.parsing import is_empty_amount, parse_amount
from docflow.domain.statement_rows import to_transactions
from docflow.domain.validators import (
    ReconcileResult,
    check_closing_balance,
    check_deposit_total,
    check_formats,
    check_required,
    check_rows,
    reconcile_running_balance,
)

_KINDS = {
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
    """Run rules 1-8. The document passes only if no value is flagged."""
    flags: dict[str, list[Flag]] = defaultdict(list)
    groundings: dict[str, Grounding] = {}

    def add_all(code: GateFlag, problems: dict[str, str]) -> None:
        for path, detail in problems.items():
            flags[path].append(Flag(code, detail))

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

    add_all(GateFlag.INVALID_FORMAT, check_formats(result.fields, result.rows))
    add_all(GateFlag.REQUIRED_MISSING, check_required(result.fields))
    recon = reconcile_running_balance(to_transactions(result.rows))
    add_all(GateFlag.BALANCE_MISMATCH, _balance_problems(result, recon))
    add_all(GateFlag.DEPOSIT_TOTAL_MISMATCH, _deposit_problems(result))
    add_all(GateFlag.ROW_STRUCTURE, check_rows(result.rows, newest_first=recon.newest_first))
    return GateDecision(dict(flags), groundings)


def _balance_problems(result: ExtractionResult, recon: ReconcileResult) -> dict[str, str]:
    rows = to_transactions(result.rows)
    problems = {cell_path(i, "balance"): "running balance does not add up" for i in recon.mismatches}
    if check_closing_balance(parse_amount(result.fields.get("balance")), rows, recon.order).ok is False:
        problems["balance"] = "differs from the balance of the last transaction"
    return problems


def _deposit_problems(result: ExtractionResult) -> dict[str, str]:
    printed = parse_amount(result.fields.get("deposit_amount"))
    if check_deposit_total(printed, to_transactions(result.rows)).ok is False:
        return {"deposit_amount": "differs from the sum of credits"}
    return {}
