"""Run Classify (and Information Extract for bank statements) and save predictions.

Usage (from the repo root, with the backend venv; this calls the paid API):
    python scripts/run_eval.py [--images data/sample_image] [--run-id <name>]

Writes to data/eval_runs/<run_id>/ (gitignored: responses hold personal data):
    raw/classify_<stem>.json, raw/extract_<stem>.json   API response bodies
    pred/<stem>.json                                    in the ground-truth format
Then score with scripts/score_eval.py --pred data/eval_runs/<run_id>/pred.
After changing the conversion or the validators, rebuild pred/ for free with
    python scripts/run_eval.py --run-id <run_id> --from-raw

`needs_review` in a prediction lists the paths to review, and `review_reasons`
says why: IE confidence "low", or an F4 validator (running balance, statement
balance vs. last row, printed deposit total vs. sum of credits). OCR confidence
and grounding are not applied yet. The shape of nested IE confidence is not
documented (docs/api-notes.md §2), so it is read best effort; check the raw
files on the first run.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from _probe_common import image_message, post_json, settings, tool_arguments
from docflow.domain.bank_statement import Transaction
from docflow.domain.confidence import low_ie_confidence_needs_review
from docflow.domain.partial_date import PartialDate
from docflow.domain.statement_rows import prepare_rows
from docflow.domain.validators import (
    check_closing_balance,
    check_deposit_total,
    reconcile_running_balance,
)
from docflow.evals.normalize import normalize_amount, normalize_date
from probe_classify import LABELS
from probe_extract import BANK_STATEMENT_SCHEMA

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".heic", ".pdf"}


def classify(key: str, base: str, image: Path) -> dict:
    schema = {"type": "string", "oneOf": [{"const": c, "description": d} for c, d in LABELS]}
    resp = post_json(f"{base}/v1/document-classification/chat/completions", key, {
        "model": "document-classify",
        "messages": image_message(image),
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "document-classify", "schema": schema},
        },
    })
    resp.raise_for_status()
    return resp.json()


def extract(key: str, base: str, image: Path) -> dict:
    resp = post_json(f"{base}/v1/information-extraction/chat/completions", key, {
        "model": "information-extract",
        "messages": image_message(image),
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "bank_statement", "schema": BANK_STATEMENT_SCHEMA},
        },
        "mode": "standard",
        "location": True,
        "location_granularity": "all",
        "confidence": True,
    })
    resp.raise_for_status()
    return resp.json()


def low_confidence_paths(values: object, prefix: str = "") -> list[str]:
    """Collect paths whose additional_values entry has confidence == "low"."""
    paths: list[str] = []
    if isinstance(values, dict):
        if values.get("confidence") == "low" and prefix:
            paths.append(prefix)
        for name, sub in values.items():
            if not name.startswith("_") and isinstance(sub, (dict, list)):
                paths += low_confidence_paths(sub, f"{prefix}.{name}" if prefix else name)
    elif isinstance(values, list):
        for i, sub in enumerate(values):
            paths += low_confidence_paths(sub, f"{prefix}[{i}]")
    return paths


def _amount(value: object) -> Decimal | None:
    text = normalize_amount(value)
    return Decimal(text) if text is not None else None


def _date(value: object) -> PartialDate | None:
    text = normalize_date(value)
    try:
        return PartialDate.parse(text) if text else None
    except ValueError:
        return None


def validation_review(fields: dict, rows: list[dict]) -> dict[str, str]:
    """Paths the F4 validators send to review, with the reason (no API calls)."""
    txs = [
        Transaction(
            date=_date(r.get("date")),
            description=str(r.get("description") or ""),
            debit=_amount(r.get("debit")),
            credit=_amount(r.get("credit")),
            balance=_amount(r.get("balance")),
            row_type=r.get("row_type") or "transaction",
        )
        for r in rows
    ]
    reasons: dict[str, str] = {}
    recon = reconcile_running_balance(txs)
    for i in recon.mismatches:
        reasons[f"transactions[{i}].balance"] = "running balance mismatch"
    if check_closing_balance(_amount(fields.get("balance")), txs, recon.order).ok is False:
        reasons["balance"] = "statement balance != last row balance"
    if check_deposit_total(_amount(fields.get("deposit_amount")), txs).ok is False:
        reasons["deposit_amount"] = "printed deposit total != sum of credits"
    return reasons


def value_at(fields: dict, rows: list[dict], path: str) -> object:
    """The extracted value at "owner_name" or "transactions[3].credit"."""
    m = re.fullmatch(r"transactions\[(\d+)\]\.(\w+)", path)
    if m:
        i = int(m[1])
        return rows[i].get(m[2]) if i < len(rows) else None
    return fields.get(path)


def to_prediction(image: Path, classify_body: dict, extract_body: dict | None) -> dict:
    category = (classify_body["choices"][0]["message"].get("content") or "").strip()
    pred: dict = {"image": image.name, "category": category}
    if extract_body is not None:
        content = json.loads(extract_body["choices"][0]["message"].get("content") or "{}")
        transactions = prepare_rows(content.pop("transactions", None) or [], _amount)
        pred["fields"] = content
        pred["transactions"] = transactions
        low = low_confidence_paths(tool_arguments(extract_body) or {})
        reasons = {
            path: "IE confidence low"
            for path in low
            if low_ie_confidence_needs_review(path, value_at(content, transactions, path))
        }
        for path, reason in validation_review(content, transactions).items():
            reasons[path] = f"{reasons[path]}; {reason}" if path in reasons else reason
        pred["needs_review"] = sorted(reasons)
        pred["review_reasons"] = reasons
    return pred


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--images", type=Path, default=Path("data/sample_image"))
    parser.add_argument("--run-id", default=datetime.now().strftime("%Y%m%d-%H%M%S"))
    parser.add_argument(
        "--from-raw", action="store_true",
        help="no API calls: rebuild pred/ from the run's saved raw/ responses",
    )
    args = parser.parse_args()

    run_dir = Path("data/eval_runs") / args.run_id
    raw_dir, pred_dir = run_dir / "raw", run_dir / "pred"
    if args.from_raw and not raw_dir.is_dir():
        raise SystemExit(f"no saved responses in {raw_dir}")
    key, base = ("", "") if args.from_raw else settings()
    raw_dir.mkdir(parents=True, exist_ok=True)
    pred_dir.mkdir(parents=True, exist_ok=True)

    def save(path: Path, body: dict) -> None:
        path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def load(path: Path) -> dict | None:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    images = sorted(p for p in args.images.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
    for image in images:
        cls_path = raw_dir / f"classify_{image.stem}.json"
        ext_path = raw_dir / f"extract_{image.stem}.json"
        if args.from_raw:
            cls_body, ext_body = load(cls_path), load(ext_path)
            if cls_body is None:
                print(f"{image.name}: no saved classify response, skipped")
                continue
            pred = to_prediction(image, cls_body, ext_body)
            save(pred_dir / f"{image.stem}.json", pred)
            print(f"{image.name}: rebuilt from raw")
            continue
        cls_body = classify(key, base, image)
        save(cls_path, cls_body)
        ext_body = None
        if (cls_body["choices"][0]["message"].get("content") or "").strip() == "bank_statement":
            ext_body = extract(key, base, image)
            save(ext_path, ext_body)
        pred = to_prediction(image, cls_body, ext_body)
        save(pred_dir / f"{image.stem}.json", pred)
        print(f"{image.name}: {pred['category']}"
              + (f", {len(pred.get('transactions', []))} rows" if ext_body else ""))
    print(f"next: python scripts/score_eval.py --pred {pred_dir}")


if __name__ == "__main__":
    main()
