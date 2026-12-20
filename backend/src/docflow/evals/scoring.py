"""Score predictions against ground truth (evals/LABELING.md has the file format).

A document (ground truth or prediction) is a dict:

    {"image": str, "category": str,
     "fields": {name: value}, "transactions": [{date, description, debit, credit, balance}],
     "needs_review": [path, ...]}   # prediction only, optional: what the gate flagged

Paths are "owner_name" or "transactions[<pred row index>].balance".
Extraction is scored only for ground-truth bank statements; it is end to end, so a
statement classified as something else scores every field as missing.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from docflow.evals.normalize import (
    amounts_equal,
    normalize_account,
    normalize_date,
    normalize_name,
    normalize_text,
    similarity,
)

FIELD_KINDS = {
    "owner_name": "name",
    "account_number": "account",
    "bank_name": "text",
    "balance": "amount",
    "deposit_amount": "amount",
}
CELL_KINDS = {
    "date": "date",
    "description": "text",
    "debit": "amount",
    "credit": "amount",
    "balance": "amount",
    "row_type": "row_type",  # scored after pairing; not used to pair rows
}
ALIGN_COLUMNS = ("date", "description", "debit", "credit", "balance")
ROW_MATCH_MIN = 0.6  # a predicted row pairs with a true row if >= 3 of 5 value cells agree


@dataclass
class ItemResult:
    path: str
    kind: str
    gt: Any
    pred: Any
    correct: bool
    similarity: float
    flagged: bool | None = None  # None: the prediction carries no gate decision


@dataclass
class TransactionResult:
    gt_rows: int
    pred_rows: int
    pairs: list[tuple[int, int]]  # (gt index, pred index)
    cells: list[ItemResult] = field(default_factory=list)
    # one per predicted row that pairs with no true row: was any of its cells
    # sent to review? (None: the prediction carries no gate decision)
    extra_rows_flagged: list[bool | None] = field(default_factory=list)


@dataclass
class DocumentResult:
    image: str
    category_gt: str
    category_pred: str | None
    fields: list[ItemResult] = field(default_factory=list)
    transactions: TransactionResult | None = None
    quality_flags: list[str] = field(default_factory=list)  # from ground-truth meta
    expected_review: bool | None = None  # ground truth: should the gate send it to review?
    routed_review: bool | None = None  # prediction: did the gate send it to review?

    @property
    def category_correct(self) -> bool:
        return self.category_gt == self.category_pred

    @property
    def items(self) -> list[ItemResult]:
        return [*self.fields, *(self.transactions.cells if self.transactions else [])]


def compare(kind: str, gt: Any, pred: Any) -> tuple[bool, float]:
    if kind == "amount":
        ok = amounts_equal(gt, pred)
        return ok, float(ok)
    if kind == "date":
        g, p = normalize_date(gt), normalize_date(pred)
        if g and p and g.startswith("--"):  # year not printed: a guessed year is fine
            p = "--" + p[-5:]
        return g == p, float(g == p)
    if kind == "row_type":  # a row without one is an ordinary transaction
        ok = (gt or "transaction") == (pred or "transaction")
        return ok, float(ok)
    if kind == "account":
        g, p = normalize_account(gt), normalize_account(pred)
        return g == p, similarity(g, p)
    norm = normalize_name if kind == "name" else normalize_text
    g, p = norm(gt), norm(pred)
    return g == p, similarity(g, p)


def _row_cells(gt_row: dict, pred_row: dict) -> list[tuple[str, str, bool, float]]:
    return [
        (col, kind, *compare(kind, gt_row.get(col), pred_row.get(col)))
        for col, kind in CELL_KINDS.items()
    ]


def _row_score(gt_row: dict, pred_row: dict) -> float:
    cells = [c for c in _row_cells(gt_row, pred_row) if c[0] in ALIGN_COLUMNS]
    return sum(ok for _, _, ok, _ in cells) / len(cells)


def align_rows(gt_rows: list[dict], pred_rows: list[dict]) -> list[tuple[int, int]]:
    """Order-preserving alignment that maximizes the total row score.

    Prediction order is tried as given and reversed (a newest-first read), and
    the better of the two wins; returned pred indexes refer to the given order.
    """
    def solve(preds: list[dict]) -> tuple[float, list[tuple[int, int]]]:
        n, m = len(gt_rows), len(preds)
        best = [[0.0] * (m + 1) for _ in range(n + 1)]
        for i in range(n - 1, -1, -1):
            for j in range(m - 1, -1, -1):
                s = _row_score(gt_rows[i], preds[j])
                take = s + best[i + 1][j + 1] if s >= ROW_MATCH_MIN else -1.0
                best[i][j] = max(take, best[i + 1][j], best[i][j + 1])
        pairs, i, j = [], 0, 0
        while i < n and j < m:
            s = _row_score(gt_rows[i], preds[j])
            if s >= ROW_MATCH_MIN and best[i][j] == s + best[i + 1][j + 1]:
                pairs.append((i, j))
                i, j = i + 1, j + 1
            elif best[i][j] == best[i + 1][j]:
                i += 1
            else:
                j += 1
        return best[0][0] if n and m else 0.0, pairs

    fwd_score, fwd = solve(pred_rows)
    rev_score, rev = solve(list(reversed(pred_rows)))
    if rev_score > fwd_score:
        last = len(pred_rows) - 1
        return sorted((i, last - j) for i, j in rev)
    return fwd


def score_document(gt: dict, pred: dict | None) -> DocumentResult:
    pred = pred or {}
    flagged = set(pred["needs_review"]) if "needs_review" in pred else None
    meta = gt.get("meta") or {}
    result = DocumentResult(
        gt["image"], gt["category"], pred.get("category"),
        quality_flags=list(meta.get("quality_flags") or []),
        expected_review=meta.get("expected_review"),
        routed_review=None if flagged is None else bool(flagged),
    )
    if gt["category"] != "bank_statement":
        return result

    gt_fields, pred_fields = gt.get("fields") or {}, pred.get("fields") or {}
    for name, kind in FIELD_KINDS.items():
        ok, sim = compare(kind, gt_fields.get(name), pred_fields.get(name))
        result.fields.append(ItemResult(
            name, kind, gt_fields.get(name), pred_fields.get(name), ok, sim,
            None if flagged is None else name in flagged,
        ))

    gt_rows, pred_rows = gt.get("transactions") or [], pred.get("transactions") or []
    pairs = align_rows(gt_rows, pred_rows)
    tx = TransactionResult(len(gt_rows), len(pred_rows), pairs)
    for gi, pj in pairs:
        for col, kind, ok, sim in _row_cells(gt_rows[gi], pred_rows[pj]):
            path = f"transactions[{pj}].{col}"
            tx.cells.append(ItemResult(
                path, kind, gt_rows[gi].get(col), pred_rows[pj].get(col), ok, sim,
                None if flagged is None else path in flagged,
            ))
    paired = {pj for _, pj in pairs}
    tx.extra_rows_flagged = [
        None if flagged is None else any(p.startswith(f"transactions[{j}].") for p in flagged)
        for j in range(len(pred_rows)) if j not in paired
    ]
    result.transactions = tx
    return result


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def aggregate(results: list[DocumentResult]) -> dict:
    report: dict[str, Any] = {"documents": len(results)}

    confusion: dict[str, Counter] = defaultdict(Counter)
    for r in results:
        confusion[r.category_gt][r.category_pred or "<none>"] += 1
    report["classification"] = {
        "accuracy": _rate(sum(r.category_correct for r in results), len(results)),
        "per_category": {
            cat: _rate(row[cat], sum(row.values())) for cat, row in sorted(confusion.items())
        },
        "confusion": {cat: dict(row) for cat, row in sorted(confusion.items())},
    }

    statements = [r for r in results if r.category_gt == "bank_statement"]
    per_field: dict[str, list[ItemResult]] = defaultdict(list)
    for r in statements:
        for item in r.fields:
            per_field[item.path].append(item)
    report["fields"] = {
        name: {
            "n": len(items),
            "accuracy": _rate(sum(i.correct for i in items), len(items)),
            "mean_similarity": round(sum(i.similarity for i in items) / len(items), 4),
        }
        for name, items in per_field.items()
    }

    gt_rows = sum(r.transactions.gt_rows for r in statements if r.transactions)
    pred_rows = sum(r.transactions.pred_rows for r in statements if r.transactions)
    matched = sum(len(r.transactions.pairs) for r in statements if r.transactions)
    precision, recall = _rate(matched, pred_rows), _rate(matched, gt_rows)
    f1 = (
        round(2 * precision * recall / (precision + recall), 4)
        if precision and recall else None
    )
    cells = [c for r in statements if r.transactions for c in r.transactions.cells]
    per_col: dict[str, list[ItemResult]] = defaultdict(list)
    for c in cells:
        per_col[c.path.rsplit(".", 1)[1]].append(c)
    report["transactions"] = {
        "gt_rows": gt_rows, "pred_rows": pred_rows, "matched_rows": matched,
        "row_precision": precision, "row_recall": recall, "row_f1": f1,
        "cell_accuracy": _rate(sum(c.correct for c in cells), len(cells)),
        "per_column": {
            col: _rate(sum(c.correct for c in items), len(items))
            for col, items in per_col.items()
        },
    }

    report["slices"] = _slices(statements)
    doc_gate = _document_gate(statements)
    if doc_gate:
        report["document_gate"] = doc_gate

    gated = [i for r in statements for i in r.items if i.flagged is not None]
    if gated:
        passed = [i for i in gated if not i.flagged]
        reviewed = [i for i in gated if i.flagged]
        false_pass = sum(not i.correct for i in passed)
        report["gate"] = {
            "items": len(gated),
            "review_rate": _rate(len(reviewed), len(gated)),
            "false_pass": false_pass,
            "false_pass_rate": _rate(false_pass, len(passed)),
            "unneeded_review": sum(i.correct for i in reviewed),
            "caught_errors": sum(not i.correct for i in reviewed),
        }
        # rows that exist only in the prediction have no cells to score above
        extra = [
            f for r in statements if r.transactions
            for f in r.transactions.extra_rows_flagged if f is not None
        ]
        report["gate"]["extra_rows"] = len(extra)
        report["gate"]["extra_rows_passed"] = sum(not f for f in extra)
    return report


def _slices(statements: list[DocumentResult]) -> dict:
    """Accuracy for clean statements, for all, and for each quality flag.

    Flagged documents stay in the totals: the slices show where errors come from,
    they do not remove anything.
    """
    groups: dict[str, list[DocumentResult]] = {"all": statements}
    groups["clean"] = [r for r in statements if not r.quality_flags]
    for flag in sorted({f for r in statements for f in r.quality_flags}):
        groups[flag] = [r for r in statements if flag in r.quality_flags]

    def stats(docs: list[DocumentResult]) -> dict:
        fields = [i for r in docs for i in r.fields]
        cells = [c for r in docs if r.transactions for c in r.transactions.cells]
        gt_rows = sum(r.transactions.gt_rows for r in docs if r.transactions)
        matched = sum(len(r.transactions.pairs) for r in docs if r.transactions)
        return {
            "documents": len(docs),
            "field_accuracy": _rate(sum(i.correct for i in fields), len(fields)),
            "row_recall": _rate(matched, gt_rows),
            "cell_accuracy": _rate(sum(c.correct for c in cells), len(cells)),
        }

    return {name: stats(docs) for name, docs in groups.items()}


def _document_gate(statements: list[DocumentResult]) -> dict | None:
    """Did the gate send the documents that need a person to review?"""
    judged = [
        r for r in statements if r.expected_review is not None and r.routed_review is not None
    ]
    if not judged:
        return None
    return {
        "documents": len(judged),
        "caught": sum(r.expected_review and r.routed_review for r in judged),
        "missed": [r.image for r in judged if r.expected_review and not r.routed_review],
        "over_review": [r.image for r in judged if not r.expected_review and r.routed_review],
    }


def document_details(result: DocumentResult) -> dict:
    """Per-document detail for the JSON report: every wrong item with both values."""
    wrong = [asdict(i) for i in result.fields if not i.correct]
    if result.transactions:
        wrong += [asdict(c) for c in result.transactions.cells if not c.correct]
    tx = result.transactions
    return {
        "image": result.image,
        "category_gt": result.category_gt,
        "category_pred": result.category_pred,
        "quality_flags": result.quality_flags,
        "expected_review": result.expected_review,
        "routed_review": result.routed_review,
        "rows": None if tx is None else {
            "gt": tx.gt_rows, "pred": tx.pred_rows, "matched": len(tx.pairs),
            "unmatched_gt": sorted(set(range(tx.gt_rows)) - {g for g, _ in tx.pairs}),
            "unmatched_pred": sorted(set(range(tx.pred_rows)) - {p for _, p in tx.pairs}),
        },
        "wrong": wrong,
    }


# (label, getter, direction): +1 higher is better, -1 lower is better.
_CompareMetric = tuple[str, Any, int]


def _get(report: dict, *keys: str) -> Any:
    for key in keys:
        if not isinstance(report, dict) or key not in report:
            return None
        report = report[key]
    return report


def _caught_share(report: dict) -> float | None:
    """Caught errors over all errors: a raw count falls when errors get rarer."""
    gate = report.get("gate")
    if not gate:
        return None
    return _rate(gate["caught_errors"], gate["caught_errors"] + gate["false_pass"])


def _comparison_metrics(base: dict, cur: dict) -> list[_CompareMetric]:
    metrics: list[_CompareMetric] = [
        ("classification accuracy", lambda r: _get(r, "classification", "accuracy"), 1),
        ("statement field accuracy", lambda r: _get(r, "slices", "all", "field_accuracy"), 1),
    ]
    names = dict.fromkeys([*(base.get("fields") or {}), *(cur.get("fields") or {})])
    metrics += [
        (f"field: {n}", lambda r, n=n: _get(r, "fields", n, "accuracy"), 1) for n in names
    ]
    metrics += [
        ("row precision", lambda r: _get(r, "transactions", "row_precision"), 1),
        ("row recall", lambda r: _get(r, "transactions", "row_recall"), 1),
        ("row F1", lambda r: _get(r, "transactions", "row_f1"), 1),
        ("cell accuracy", lambda r: _get(r, "transactions", "cell_accuracy"), 1),
    ]
    cols = dict.fromkeys([
        *(_get(base, "transactions", "per_column") or {}),
        *(_get(cur, "transactions", "per_column") or {}),
    ])
    metrics += [
        (f"column: {c}", lambda r, c=c: _get(r, "transactions", "per_column", c), 1)
        for c in cols
    ]
    metrics += [
        ("gate: review rate", lambda r: _get(r, "gate", "review_rate"), -1),
        ("gate: false passes", lambda r: _get(r, "gate", "false_pass"), -1),
        ("gate: false-pass rate", lambda r: _get(r, "gate", "false_pass_rate"), -1),
        ("gate: share of errors caught", _caught_share, 1),
        ("gate: unneeded reviews", lambda r: _get(r, "gate", "unneeded_review"), -1),
        ("gate: extra rows passed", lambda r: _get(r, "gate", "extra_rows_passed"), -1),
        ("routing: missed documents",
         lambda r: None if "document_gate" not in r else len(r["document_gate"]["missed"]), -1),
        ("routing: unneeded documents",
         lambda r: None if "document_gate" not in r
         else len(r["document_gate"]["over_review"]), -1),
    ]
    return metrics


def compare_reports(base: dict, cur: dict) -> list[dict]:
    """One row per metric: both values, the change, and whether it got better."""
    rows = []
    for label, get, direction in _comparison_metrics(base, cur):
        b, c = get(base), get(cur)
        if b is None and c is None:
            continue
        if b is None or c is None:
            verdict, delta = "new" if b is None else "dropped", None
        else:
            delta = round(c - b, 4)
            verdict = "same" if delta == 0 else (
                "better" if delta * direction > 0 else "worse"
            )
        rows.append({"metric": label, "base": b, "current": c, "delta": delta,
                     "verdict": verdict, "lower_is_better": direction < 0})
    return rows


_VERDICT_MARK = {"better": "▲ better", "worse": "▼ worse", "same": "= same",
                 "new": "new", "dropped": "dropped"}


def _bar(value: float, width: int = 20) -> str:
    filled = round(max(0.0, min(1.0, value)) * width)
    return "█" * filled + "░" * (width - filled)


def comparison_markdown(base_name: str, base: dict, cur_name: str, cur: dict) -> str:
    """Summary of a run against an earlier one, for the top of report.md."""
    rows = compare_reports(base, cur)
    counts = Counter(r["verdict"] for r in rows)
    lines = [
        f"## Compared with `{base_name}`", "",
        (
            f"**{counts['better']} better, {counts['worse']} worse, {counts['same']} same**"
            + (f", {counts['new']} new" if counts["new"] else "")
            + (f", {counts['dropped']} dropped" if counts["dropped"] else "")
            + f" (of {len(rows)} metrics)."
        ),
    ]
    differs = [
        what for what, b, c in [
            ("documents", base.get("documents"), cur.get("documents")),
            ("true rows", _get(base, "transactions", "gt_rows"),
             _get(cur, "transactions", "gt_rows")),
            ("gated items", _get(base, "gate", "items"), _get(cur, "gate", "items")),
        ] if b is not None and c is not None and b != c
    ]
    if differs:
        lines += ["", (
            f"> The two runs differ in {', '.join(differs)}: "
            "the ground truth or the sample set changed, so compare with care."
        )]
    worse = [r["metric"] for r in rows if r["verdict"] == "worse"]
    if worse:
        lines += ["", "Worse: " + ", ".join(worse)]

    lines += ["", f"| metric | `{base_name}` | `{cur_name}` | change | |", "|---|---|---|---|---|"]
    for r in rows:
        name = r["metric"] + (" (lower is better)" if r["lower_is_better"] else "")
        delta = "" if r["delta"] is None else f"{r['delta']:+g}"
        lines.append(
            f"| {name} | {r['base']} | {r['current']} | {delta} | {_VERDICT_MARK[r['verdict']]} |"
        )

    rates = [
        r for r in rows
        if not r["lower_is_better"] and r["base"] is not None and r["current"] is not None
    ]
    if rates:
        label_w = max(len(r["metric"]) for r in rates)
        run_w = max(len(base_name), len(cur_name))
        chart = []
        for r in rates:
            chart.append(f"{r['metric']:<{label_w}}  {base_name:<{run_w}}  "
                         f"{_bar(r['base'])} {r['base']:.2f}")
            mark = {"better": " ▲", "worse": " ▼"}.get(r["verdict"], "")
            chart.append(f"{'':<{label_w}}  {cur_name:<{run_w}}  "
                         f"{_bar(r['current'])} {r['current']:.2f}{mark}")
        lines += ["", "Accuracy (0 to 1):", "", "```text", *chart, "```"]
    return "\n".join(lines) + "\n"


def _when(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def run_times_markdown(times: dict) -> str:
    """The "when" table at the top of report.md (times as score_eval.run_times gives them)."""
    def stamp(iso: str | None, base: str | None = None) -> str:
        if iso is None:
            return "unknown"
        t = _when(iso)
        if base is not None and _when(base).date() == t.date():
            return t.strftime("%H:%M:%S")
        return t.strftime("%Y-%m-%d %H:%M:%S")

    called = times.get("api_called")
    zone = next(
        (_when(t).strftime("UTC%z") for t in [*(called or []), times.get("scored")] if t), ""
    )
    zone = f"{zone[:-2]}:{zone[-2:]}" if zone else ""
    rows = [
        ("API called", "unknown (no response times in raw/)" if not called
         else f"{stamp(called[0])} – {stamp(called[1], called[0])}"),
        ("Predictions built", stamp(times.get("predictions_built"))),
        ("Scored", stamp(times.get("scored"))),
    ]
    lines = ["| When | " + zone + " |", "|---|---|", *(f"| {k} | {v} |" for k, v in rows)]
    return "\n".join(lines) + "\n"


def to_markdown(report: dict, comparison: str | None = None) -> str:
    cls = report["classification"]
    preds = sorted({p for row in cls["confusion"].values() for p in row})
    lines = [
        "# Eval report", "",
        f"Documents: {report['documents']}", "",
        *([run_times_markdown(report["run_times"])] if report.get("run_times") else []),
        *([comparison] if comparison else []),
        "## Classification", "",
        f"Accuracy: {cls['accuracy']}", "",
        "| true \\ predicted | " + " | ".join(preds) + " |",
        "|---" * (len(preds) + 1) + "|",
    ]
    for cat, row in cls["confusion"].items():
        lines.append(f"| {cat} | " + " | ".join(str(row.get(p, 0)) for p in preds) + " |")

    lines += ["", "## Bank statement fields", "", "| field | n | accuracy | mean similarity |",
              "|---|---|---|---|"]
    for name, f in report["fields"].items():
        lines.append(f"| {name} | {f['n']} | {f['accuracy']} | {f['mean_similarity']} |")

    tx = report["transactions"]
    lines += [
        "", "## Transactions", "",
        (
            f"Rows: {tx['matched_rows']} matched / {tx['gt_rows']} true / "
            f"{tx['pred_rows']} predicted (precision {tx['row_precision']}, "
            f"recall {tx['row_recall']}, F1 {tx['row_f1']})"
        ),
        "",
        f"Cell accuracy on matched rows: {tx['cell_accuracy']}", "",
        "| column | accuracy |", "|---|---|",
        *(f"| {col} | {acc} |" for col, acc in tx["per_column"].items()),
        "", "## By data quality", "",
        "Flagged documents stay in `all`; each row is a slice, not an exclusion.", "",
        "| slice | documents | field accuracy | row recall | cell accuracy |",
        "|---|---|---|---|---|",
        *(
            f"| {name} | {s['documents']} | {s['field_accuracy']} | {s['row_recall']} "
            f"| {s['cell_accuracy']} |"
            for name, s in report["slices"].items()
        ),
    ]
    if "gate" in report:
        g = report["gate"]
        lines += [
            "", "## Confidence gate", "",
            (
                f"Review rate {g['review_rate']}; false passes {g['false_pass']} "
                f"(rate {g['false_pass_rate']}); caught errors {g['caught_errors']}; "
                f"unneeded reviews {g['unneeded_review']}"
            ),
            *(
                ["", (f"Extra rows (in the prediction only): {g['extra_rows']}; "
                       f"passed without review {g['extra_rows_passed']}")]
                if "extra_rows" in g else []
            ),
        ]
    if "document_gate" in report:
        d = report["document_gate"]
        lines += [
            "", "## Document routing", "",
            (
                f"Documents that should go to review and did: {d['caught']}; "
                f"missed: {len(d['missed'])} {d['missed'] or ''}; "
                f"sent to review without need: {len(d['over_review'])} {d['over_review'] or ''}"
            ),
        ]
    return "\n".join(lines) + "\n"
