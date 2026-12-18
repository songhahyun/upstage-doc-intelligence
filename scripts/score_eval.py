"""Score a prediction folder against ground truth (offline; no API calls).

Usage (from the repo root, with the backend venv):
    python scripts/score_eval.py --pred data/eval_runs/<run_id>/pred \
        [--gt data/ground_truth] [--out data/eval_runs/<run_id>] [--verified-only]

Writes report.json (summary + every wrong item) and report.md to --out
(default: the parent of --pred), and prints the markdown summary.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from docflow.evals.scoring import (
    aggregate,
    document_details,
    score_document,
    to_markdown,
)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pred", type=Path, required=True)
    parser.add_argument("--gt", type=Path, default=Path("data/ground_truth"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--verified-only", action="store_true",
                        help="skip ground-truth files whose meta.verified is not true")
    args = parser.parse_args()
    out = args.out or args.pred.parent

    gt_files = sorted(args.gt.glob("*.json"))
    if not gt_files:
        sys.exit(f"no ground truth in {args.gt}")
    results, unverified, missing = [], [], []
    for gt_path in gt_files:
        gt = load(gt_path)
        if not (gt.get("meta") or {}).get("verified"):
            if args.verified_only:
                continue
            unverified.append(gt_path.stem)
        pred_path = args.pred / gt_path.name
        if not pred_path.exists():
            missing.append(gt_path.stem)
        results.append(score_document(gt, load(pred_path) if pred_path.exists() else None))

    report = aggregate(results)
    report["unverified_ground_truth"] = unverified
    report["missing_predictions"] = missing
    report["details"] = [document_details(r) for r in results]
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )
    markdown = to_markdown(report)
    if unverified:
        markdown += f"\n> {len(unverified)} ground-truth file(s) are not verified yet.\n"
    if missing:
        markdown += f"\n> {len(missing)} prediction(s) missing: scored as empty.\n"
    (out / "report.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"written: {out / 'report.json'}, {out / 'report.md'}")


if __name__ == "__main__":
    main()
