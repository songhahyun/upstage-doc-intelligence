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


# First-level properties must be string/number/integer/array (no objects); see api-notes §2.
BANK_STATEMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "owner_name": _field("string", "Name of the account holder"),
        "account_number": _field("string", "The account holder's own account number"),
        "bank_name": _field("string", "Name of the bank issuing the statement"),
        "balance": _field("number", "Closing or current balance printed on the statement"),
        "deposit_amount": _field(
            "number", "Total deposits (credits) in the statement period, if printed"
        ),
        "transactions": {
            "type": "array",
            "description": "Transaction table rows, in printed order",
            "items": {
                "type": "object",
                "properties": {
                    "date": _field("string", "Transaction date as printed"),
                    "description": _field("string", "Transaction description"),
                    "debit": _field("number", "Withdrawal amount"),
                    "credit": _field("number", "Deposit amount"),
                    "balance": _field("number", "Running balance after the transaction"),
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
