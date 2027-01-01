"""Upstage Information Extract client with word locations and confidence.

Feature: F3 (see docs/design.md, docs/api-notes.md §2)

The values are a JSON string in `choices[0].message.content`. Confidence and locations are
in the tool-call arguments (a JSON string too), which mirror the schema; each leaf is
{_value, confidence, page, word_coordinates}. Unprinted values have no word boxes.
"""
from __future__ import annotations

import base64
import json
from decimal import Decimal
from typing import Any

from docflow.clients.base import OnAttempt, RateLimiter, UpstageCallError, UpstageHttp
from docflow.domain.balance_rows import rows_outside_table
from docflow.domain.extraction import ROW_FIELDS, STATEMENT_FIELDS, ExtractionResult, cell_path
from docflow.domain.grounding import Location, box_of
from docflow.domain.parsing import parse_amount
from docflow.domain.statement_rows import prepare_rows

PATH = "/v1/information-extraction/chat/completions"
MODEL = "information-extract"
ENDPOINT = "information-extract"
MODE = "standard"  # sent explicitly, so the price tier is known (docs/api-notes.md, decisions)


def _field(kind: str, description: str) -> dict:
    return {"type": kind, "description": description}


AS_PRINTED = (
    "exactly as printed, with its currency symbol and separators; "
    "empty string if not printed"
)

# First-level properties must be string/number/integer/array (no objects); see api-notes §2.
# Amounts are strings: a number type turns blank cells into 0, and the printed text is
# what the grounding check compares with OCR. docflow.domain.parsing parses them.
BANK_STATEMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "owner_name": _field("string", "Name of the account holder"),
        "account_number": _field("string", "The account holder's own account number"),
        "bank_name": _field("string", "Name of the bank issuing the statement"),
        "balance": _field(
            "string",
            "Closing or end balance of the statement period: from a printed summary, "
            "otherwise the balance of the closing (end balance) row of the transaction "
            f"table; {AS_PRINTED}",
        ),
        "opening_balance": _field(
            "string",
            "Opening, start or brought-forward balance of the statement period from a "
            f"printed summary, not from the transaction table; {AS_PRINTED}",
        ),
        "deposit_amount": _field(
            "string",
            "Total deposits (money in) for the statement period from a printed summary: "
            "one amount only, the one labelled as deposits or money in, never several "
            f"summary amounts together; {AS_PRINTED}",
        ),
        "transactions": {
            "type": "array",
            "description": (
                "Every row printed in the transaction table, in printed order. Opening "
                "(brought forward, start) and closing (end) balance rows are included only "
                "if they are printed inside the table; never make a row from a summary or "
                "an account overview. Text below or "
                "beside the table (footer, bank address, sort code, page numbers, notices) "
                "is not a row"
            ),
            "items": {
                "type": "object",
                "properties": {
                    "row_type": _field(
                        "string",
                        "'opening' for an opening, start or brought-forward balance row; "
                        "'closing' for a closing or end balance row; "
                        "'transaction' for every other row",
                    ),
                    "date": _field("string", "Date as printed; empty string if the row has none"),
                    "description": _field("string", "Description column text, as printed"),
                    "debit": _field(
                        "string",
                        "Amount in the money-out column (Money out, Withdrawals, Paid out, "
                        "Debit, Transfer); decide by the column, not by the description; "
                        f"{AS_PRINTED}",
                    ),
                    "credit": _field(
                        "string",
                        "Amount in the money-in column (Money in, Deposits, Paid In, Credit); "
                        f"decide by the column, not by the description; {AS_PRINTED}",
                    ),
                    "balance": _field(
                        "string",
                        "Balance after this row, one amount only; "
                        "for a closing row, the end balance amount even when it is printed "
                        "on the line below its label; never put the next row's amount here; "
                        f"{AS_PRINTED}",
                    ),
                },
            },
        },
    },
}


class ExtractError(Exception):
    """OCR or extraction failed; `code` becomes the document's error_code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def request_body(image: bytes) -> dict[str, Any]:
    url = "data:application/octet-stream;base64," + base64.b64encode(image).decode("ascii")
    return {
        "model": MODEL,
        "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}]}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "bank_statement", "schema": BANK_STATEMENT_SCHEMA},
        },
        "mode": MODE,
        "location": True,
        "location_granularity": "word",
        "confidence": True,
    }


def parse_locations(values: object, prefix: str = "") -> dict[str, Location]:
    """Map "owner_name" / "transactions[3].credit" to the page and word boxes read."""
    return {
        path: Location(
            int(leaf.get("page") or -1),
            tuple(box_of(w) for w in leaf.get("word_coordinates") or [] if w),
        )
        for path, leaf in _leaves(values, prefix)
    }


def parse_confidences(values: object) -> dict[str, str]:
    """Map each path to its categorical confidence ("high" or "low")."""
    return {
        path: leaf["confidence"]
        for path, leaf in _leaves(values)
        if leaf.get("confidence") in ("high", "low")
    }


def _leaves(values: object, prefix: str = "") -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    if isinstance(values, dict):
        if "_value" in values and prefix:
            found.append((prefix, values))
        for name, sub in values.items():
            if not name.startswith("_") and isinstance(sub, (dict, list)):
                found += _leaves(sub, f"{prefix}.{name}" if prefix else name)
    elif isinstance(values, list):
        for i, sub in enumerate(values):
            found += _leaves(sub, f"{prefix}[{i}]")
    return found


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float, Decimal)):
        return format(Decimal(str(value)), "f")
    return str(value)


def _bad(message: str) -> ExtractError:
    return ExtractError("extract_bad_response", message)


def parse_response(body: dict[str, Any]) -> ExtractionResult:
    """Build the normalized result. Also used to re-read a stored raw response."""
    try:
        message = body["choices"][0]["message"]
        content = json.loads(message["content"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise _bad("Response has no JSON content.") from exc
    if not isinstance(content, dict):
        raise _bad("Content is not an object.")
    printed = content.get("transactions") or []
    if not isinstance(printed, list) or not all(isinstance(r, dict) for r in printed):
        raise _bad("transactions is not a list of rows.")
    printed = [{name: _text(row.get(name)) for name in ROW_FIELDS} for row in printed]

    try:
        args = message["tool_calls"][0]["function"]["arguments"]
        args = json.loads(args) if isinstance(args, str) else args
        locations, confidences = parse_locations(args), parse_confidences(args)
    except (KeyError, IndexError, TypeError, ValueError):
        # Values without evidence: the gate finds no location and sends them to review.
        args, locations, confidences = {}, {}, {}

    rows = prepare_rows(printed, parse_amount)
    # Stored responses from before `opening_balance` keep all rows: the review data of their
    # documents refers to the row numbers.
    outside = rows_outside_table(rows, locations) if "opening_balance" in content else set()
    evidence = args.get("transactions") if isinstance(args, dict) else None
    if outside and isinstance(evidence, list) and len(evidence) == len(printed):
        keep = [i for i in range(len(printed)) if i not in outside]
        printed = [printed[i] for i in keep]
        args = args | {"transactions": [evidence[i] for i in keep]}
        locations, confidences = parse_locations(args), parse_confidences(args)
        rows = prepare_rows(printed, parse_amount)

    # A date or row type we set ourselves is not the model's, and neither is its confidence.
    for i, (row, prepared) in enumerate(zip(printed, rows, strict=True)):
        for name in ("date", "row_type"):
            if row[name].strip().lower() != prepared[name].strip().lower():
                confidences.pop(cell_path(i, name), None)

    return ExtractionResult(
        fields={name: _text(content.get(name)) for name in STATEMENT_FIELDS},
        rows=rows,
        confidences=confidences,
        locations=locations,
        raw=body,
    )


class UpstageExtractClient:
    def __init__(
        self,
        http: UpstageHttp,
        *,
        limiter: RateLimiter | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.http = http
        self.limiter = limiter
        self.timeout_seconds = timeout_seconds

    def extract(self, image: bytes, *, on_attempt: OnAttempt) -> ExtractionResult:
        try:
            resp = self.http.post_json(
                PATH,
                request_body(image),
                endpoint=ENDPOINT,
                on_attempt=on_attempt,
                pages_billed=1,  # single-page images only (design §7)
                mode=MODE,
                limiter=self.limiter,
                timeout_seconds=self.timeout_seconds,
            )
        except UpstageCallError as exc:
            code = exc.code if exc.code == "missing_api_key" else f"extract_{exc.code}"
            raise ExtractError(code, str(exc)) from exc
        if not resp.is_success:
            raise ExtractError(
                f"extract_http_{resp.status_code}",
                f"Information Extract returned HTTP {resp.status_code}.",
            )
        try:
            body = resp.json()
        except ValueError as exc:
            raise _bad("Response is not JSON.") from exc
        return parse_response(body)
