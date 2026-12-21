"""Run Classify (and Information Extract + OCR for bank statements) and save predictions.

Usage (from the repo root, with the backend venv; this calls the paid API):
    python scripts/run_eval.py [--images data/probe_images/dataset] [--run-id <name>]

Writes to data/eval_runs/<run_id>/ (gitignored: responses hold personal data):
    raw/classify_<stem>.json, raw/extract_<stem>.json,
    raw/ocr_<stem>.json                                 API response bodies
    pred/<stem>.json                                    in the ground-truth format
Then score with scripts/score_eval.py --pred data/eval_runs/<run_id>/pred.
After changing the conversion or the validators, rebuild pred/ for free with
    python scripts/run_eval.py --run-id <run_id> --from-raw

`needs_review` in a prediction lists the paths to review, and `review_reasons`
says why, by F4 rule (docs/design.md):
  1. IE confidence "low" (not for an empty optional field)
  2. OCR confidence of the words under the value < tau_ocr
  3. grounding: the OCR text at the value's word boxes differs from the value
  4. format: an amount that is not one number, an unreadable date, ...
  5. a required field is empty; a balance row without a balance, a row
     without any amount, a row after the closing row
  6. running balance, statement balance vs. last row, deposit total vs. credits
With --from-raw, a run saved before OCR was added has no raw/ocr_*.json; rules
2 and 3 are then skipped for that document.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import httpx
from _probe_common import TIMEOUT, image_message, post_json, settings, tool_arguments
from docflow.clients.upstage_extract import parse_locations
from docflow.clients.upstage_ocr import parse_ocr_pages
from docflow.config import get_settings
from docflow.domain.bank_statement import Transaction
from docflow.domain.confidence import low_ie_confidence_needs_review
from docflow.domain.grounding import ground
from docflow.domain.partial_date import PartialDate
from docflow.domain.statement_rows import prepare_rows
from docflow.domain.validators import (
    check_closing_balance,
    check_deposit_total,
    check_formats,
    check_required,
    check_rows,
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


def ocr(key: str, base: str, image: Path) -> dict:
    with image.open("rb") as fh:
        resp = httpx.post(
            f"{base}/v1/document-digitization",
            headers={"Authorization": f"Bearer {key}"},
            data={"model": "ocr"},
            files={"document": (image.name, fh)},
            timeout=TIMEOUT,
        )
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


GROUND_KINDS = {"balance": "amount", "deposit_amount": "amount", "debit": "amount",
                "credit": "amount", "date": "date"}


def grounding_review(fields: dict, rows: list[dict], extract_args: dict,
                     ocr_body: dict) -> dict[str, str]:
    """Rules 2 and 3: each non-empty value against the OCR words at its word boxes."""
    pages = parse_ocr_pages(ocr_body)
    tau_ocr = get_settings().tau_ocr
    reasons: dict[str, str] = {}
    for path, location in parse_locations(extract_args).items():
        field = path.rsplit(".", 1)[-1]
        if field == "row_type":  # inferred, not printed
            continue
        value = value_at(fields, rows, path)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        m = re.fullmatch(r"transactions\[(\d+)\]\.date", path)
        if m and rows[int(m[1])].get("date_carried"):
            continue
        result = ground(GROUND_KINDS.get(field, "text"), value, location, pages)
        if found := result.reasons(tau_ocr):
            reasons[path] = "; ".join(found)
    return reasons


def _merge(into: dict[str, str], more: dict[str, str]) -> None:
    for path, reason in more.items():
        into[path] = f"{into[path]}; {reason}" if path in into else reason


def value_at(fields: dict, rows: list[dict], path: str) -> object:
    """The extracted value at "owner_name" or "transactions[3].credit"."""
    m = re.fullmatch(r"transactions\[(\d+)\]\.(\w+)", path)
    if m:
        i = int(m[1])
        return rows[i].get(m[2]) if i < len(rows) else None
    return fields.get(path)


def to_prediction(image: Path, classify_body: dict, extract_body: dict | None,
                  ocr_body: dict | None = None) -> dict:
    category = (classify_body["choices"][0]["message"].get("content") or "").strip()
    pred: dict = {"image": image.name, "category": category}
    if extract_body is not None:
        content = json.loads(extract_body["choices"][0]["message"].get("content") or "{}")
        transactions = prepare_rows(content.pop("transactions", None) or [], _amount)
        pred["fields"] = content
        pred["transactions"] = transactions
        args = tool_arguments(extract_body) or {}
        reasons = {
            path: "IE confidence low"
            for path in low_confidence_paths(args)
            if low_ie_confidence_needs_review(path, value_at(content, transactions, path))
        }
        if ocr_body is not None:
            _merge(reasons, grounding_review(content, transactions, args, ocr_body))
        _merge(reasons, check_formats(content, transactions))
        _merge(reasons, check_required(content))
        _merge(reasons, check_rows(transactions))
        _merge(reasons, validation_review(content, transactions))
        pred["needs_review"] = sorted(reasons)
        pred["review_reasons"] = reasons
    return pred


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--images", type=Path, default=Path("data/probe_images/dataset"))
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
        ocr_path = raw_dir / f"ocr_{image.stem}.json"
        if args.from_raw:
            cls_body, ext_body, ocr_body = load(cls_path), load(ext_path), load(ocr_path)
            if cls_body is None:
                print(f"{image.name}: no saved classify response, skipped")
                continue
            if ext_body is not None and ocr_body is None:
                print(f"{image.name}: no saved OCR response, grounding skipped")
            pred = to_prediction(image, cls_body, ext_body, ocr_body)
            save(pred_dir / f"{image.stem}.json", pred)
            print(f"{image.name}: rebuilt from raw")
            continue
        cls_body = classify(key, base, image)
        save(cls_path, cls_body)
        ext_body = ocr_body = None
        if (cls_body["choices"][0]["message"].get("content") or "").strip() == "bank_statement":
            ext_body = extract(key, base, image)
            save(ext_path, ext_body)
            ocr_body = ocr(key, base, image)
            save(ocr_path, ocr_body)
        pred = to_prediction(image, cls_body, ext_body, ocr_body)
        save(pred_dir / f"{image.stem}.json", pred)
        print(f"{image.name}: {pred['category']}"
              + (f", {len(pred.get('transactions', []))} rows" if ext_body else ""))
    print(f"next: python scripts/score_eval.py --pred {pred_dir}")


if __name__ == "__main__":
    main()
