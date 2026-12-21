"""M0 probe: Upstage Document Classify (docs/api-notes.md §1).

Usage: python scripts/probe_classify.py IMAGE [IMAGE ...]
Include at least one image that is none of the four types, to see what `others` does.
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

LABELS = [
    ("invoice", "Commercial invoice requesting payment, with itemized charges and billing details"),
    ("receipt", "Proof of payment from a store or service, usually with items and a paid total"),
    ("passport", "Passport identity page with photo, personal details and a machine-readable zone"),
    ("bank_statement", "Bank account statement listing transactions and balances for a period"),
    ("others", "Any document or image that is none of the above"),
]


def main() -> None:
    key, base = settings()
    url = f"{base}/v1/document-classification/chat/completions"
    schema = {"type": "string", "oneOf": [{"const": c, "description": d} for c, d in LABELS]}
    for sample in sample_paths(sys.argv[1:]):
        body = {
            "model": "document-classify",
            "messages": image_message(sample),
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "document-classify", "schema": schema},
            },
        }
        resp = post_json(url, key, body)
        out = save_fixture("classify", sample, resp)
        print(f"{sample.name}: HTTP {resp.status_code} -> {out}")
        if resp.is_success:
            data = resp.json()
            print("  label:", data["choices"][0]["message"].get("content"))
            print("  additional_values:", json.dumps(tool_arguments(data), ensure_ascii=False))
            print("  usage:", data.get("usage"))
        else:
            print("  error:", resp.text[:500])


if __name__ == "__main__":
    main()
