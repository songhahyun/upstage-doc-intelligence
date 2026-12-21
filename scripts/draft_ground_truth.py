"""Draft ground-truth files from nn-auto-bench-ds `accepted` labels (evals/LABELING.md).

Usage (from the repo root, with the backend venv):
    python scripts/draft_ground_truth.py --metadata <metadata.jsonl> \
        [--images data/probe_images/dataset] [--out data/ground_truth] [--force]

Download metadata.jsonl from
https://huggingface.co/datasets/nanonets/nn-auto-bench-ds/resolve/main/metadata.jsonl

Every draft has meta.verified = false. The dataset has no transaction tables and
its labels contain OCR slips, so a person must check each file against the image,
add transactions, and then set verified = true. Existing files are kept unless
--force is given, so manual edits survive a re-run.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

from docflow.evals.normalize import normalize_amount

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".heic"}
HONORIFIC = re.compile(r"^(mr|mrs|ms|miss|dr|prof|sir|madam)\.?\s+", re.IGNORECASE)

# The dataset has no category column; the queried label set identifies the type.
CATEGORY_MARKERS = [
    ("passport", {"passport_no", "mrz"}),
    ("bank_statement", {"closing_balance", "statement_date", "statement_period", "sort_code"}),
    ("receipt", {"doc_no_receipt_no"}),
    ("invoice", {"invoice_number", "invoice_date", "invoice_amount"}),
]


def _as_list(value: object) -> list[str]:
    """Queried_labels is stored as a Python-literal string, e.g. "['a', 'b']"."""
    if isinstance(value, str):
        try:
            value = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return []
    return [str(v) for v in value] if isinstance(value, (list, tuple)) else []


def guess_category(queried_labels: object) -> str:
    labels = set(_as_list(queried_labels))
    for category, markers in CATEGORY_MARKERS:
        if labels & markers:
            return category
    return "others"


def index_metadata(path: Path) -> dict[str, dict]:
    """Map image stem -> {accepted, labels}, including context (ctx_1) images."""
    index: dict[str, dict] = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            index[Path(row["image_path"]).stem] = {
                "accepted": row.get("accepted") or {},
                "labels": row.get("Queried_labels") or [],
            }
            ctx = row.get("ctx_1_image_path")
            if ctx and Path(ctx).stem not in index:
                # Context images share the main row's document type and label set.
                index[Path(ctx).stem] = {
                    "accepted": row.get("ctx_1_accepted") or {},
                    "labels": row.get("Queried_labels") or [],
                }
    return index


def _value(fields: dict, name: str) -> str | None:
    value = (fields.get(name) or {}).get("value")
    if value is None:
        return None
    value = re.sub(r"\s+", " ", str(value)).strip()
    return value or None


def draft(image: Path, entry: dict) -> dict:
    fields = entry["accepted"].get("fields") or {}
    category = guess_category(entry["labels"])
    doc: dict = {"image": image.name, "category": category}
    if category == "bank_statement":
        owner = _value(fields, "account_name")
        doc["fields"] = {
            "owner_name": HONORIFIC.sub("", owner) if owner else None,
            "account_number": _value(fields, "account_number"),
            "bank_name": _value(fields, "bank_name"),
            "balance": normalize_amount(_value(fields, "closing_balance")),
            "deposit_amount": None,  # not labelled in the dataset
        }
        doc["transactions"] = []  # the dataset has no table labels: add by hand
        doc["meta"] = {"order": None}
    doc.setdefault("meta", {}).update({
        "source": "nn-auto-bench-ds accepted (draft)",
        "verified": False,
        "quality_flags": [],
        **({"expected_review": None} if category == "bank_statement" else {}),
        "notes": "",
        "dataset_fields": {k: _value(fields, k) for k in sorted(fields)},
    })
    return doc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--images", type=Path, default=Path("data/probe_images/dataset"))
    parser.add_argument("--out", type=Path, default=Path("data/ground_truth"))
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    args = parser.parse_args()

    index = index_metadata(args.metadata)
    images = sorted(p for p in args.images.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
    if not images:
        sys.exit(f"no images in {args.images}")
    args.out.mkdir(parents=True, exist_ok=True)
    for image in images:
        target = args.out / f"{image.stem}.json"
        entry = index.get(image.stem)
        if entry is None:
            print(f"{image.name}: not in metadata, skipped")
            continue
        if target.exists() and not args.force:
            print(f"{image.name}: {target} exists, kept")
            continue
        doc = draft(image, entry)
        target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{image.name}: {doc['category']} -> {target}")


if __name__ == "__main__":
    main()
