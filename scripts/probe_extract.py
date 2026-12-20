"""M0 probe: Upstage Information Extract (docs/api-notes.md §2).

Usage: python scripts/probe_extract.py BANK_STATEMENT_IMAGE [...]
Requests location_granularity=all and confidence, to see whether nested
transactions[] cells get locations/confidence and how absent fields come back.
"""

from __future__ import annotations

import json
import sys

from _probe_common import (
    image_message,
    post_json,
    sample_paths,
    save_fixture,
    settings,
    tool_arguments,
)


def _field(kind: str, description: str) -> dict:
    return {"type": kind, "description": description}


AS_PRINTED = (
    "exactly as printed, with its currency symbol and separators; "
    "empty string if not printed"
)

# First-level properties must be string/number/integer/array (no objects); see api-notes §2.
# Amounts are strings: a number type turns blank cells into 0, and the printed text is
# what the grounding check compares with OCR. docflow.evals.normalize parses them.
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
        "deposit_amount": _field(
            "string",
            "Total deposits (money in) for the statement period from a printed summary: "
            "one amount only, the one labelled as deposits or money in, never several "
            f"summary amounts together; {AS_PRINTED}",
        ),
        "transactions": {
            "type": "array",
            "description": (
                "Every row of the transaction table in printed order, including opening "
                "(brought forward, start) and closing (end) balance rows. Text below or "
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


def main() -> None:
    key, base = settings()
    url = f"{base}/v1/information-extraction/chat/completions"
    for sample in sample_paths(sys.argv[1:]):
        body = {
            "model": "information-extract",
            "messages": image_message(sample),
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "bank_statement", "schema": BANK_STATEMENT_SCHEMA},
            },
            # extra_body in the OpenAI SDK = top-level keys in the raw request.
            "mode": "standard",
            "location": True,
            "location_granularity": "all",
            "confidence": True,
        }
        resp = post_json(url, key, body)
        out = save_fixture("extract", sample, resp)
        print(f"{sample.name}: HTTP {resp.status_code} -> {out}")
        if not resp.is_success:
            print("  error:", resp.text[:500])
            continue
        data = resp.json()
        print("  content:", data["choices"][0]["message"].get("content"))
        args = tool_arguments(data) or {}
        print("  additional_values keys:", list(args))
        txs = args.get("transactions")
        first = txs[0] if isinstance(txs, list) and txs else txs
        print("  transactions additional_values (first item):")
        print("   ", json.dumps(first, ensure_ascii=False)[:800])
        print("  usage:", data.get("usage"))


if __name__ == "__main__":
    main()
