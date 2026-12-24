import copy

from docflow.evals.scoring import (
    aggregate,
    align_rows,
    compare_reports,
    comparison_markdown,
    document_details,
    score_document,
    to_markdown,
)

GT = {
    "image": "s.jpg",
    "category": "bank_statement",
    "fields": {
        "owner_name": "Nikolaou Iakovos",
        "account_number": "35127972",
        "bank_name": None,
        "balance": "300.00",
        "deposit_amount": "150.00",
    },
    "transactions": [
        {"date": "2013-01-18", "description": "Received from IBM", "debit": None,
         "credit": "100.00", "balance": "200.00"},
        {"date": "--02-14", "description": "Payment to NatWest", "debit": "50.00",
         "credit": None, "balance": "150.00"},
        {"date": "2013-03-21", "description": "Received from Microsoft", "debit": None,
         "credit": "150.00", "balance": "300.00"},
    ],
}


def _pred(**changes):
    pred = copy.deepcopy(GT)
    pred.update(changes)
    return pred


def test_perfect_prediction_with_printed_formats():
    pred = _pred(
        fields={"owner_name": "Mr. NIKOLAOU IAKOVOS", "account_number": "3512 7972",
                "balance": "€ 300", "deposit_amount": 150},
        transactions=[
            {"date": "18 Jan 13", "description": "Received from IBM", "credit": "100",
             "balance": "200"},
            {"date": "14 Feb 2013", "description": "Payment to NatWest", "debit": "50",
             "balance": "150"},  # a guessed year is fine when none is printed
            {"date": "21/03/2013", "description": "Received from Microsoft", "credit": "150",
             "balance": "300"},
        ],
    )
    result = score_document(GT, pred)
    assert result.category_correct
    assert all(f.correct for f in result.fields)
    assert result.transactions.pairs == [(0, 0), (1, 1), (2, 2)]
    assert all(c.correct for c in result.transactions.cells)


def test_hallucinated_null_field_is_wrong():
    pred = _pred(fields={**GT["fields"], "bank_name": "HSBC"})
    wrong = [f.path for f in score_document(GT, pred).fields if not f.correct]
    assert wrong == ["bank_name"]


def test_missing_and_extra_rows():
    extra = {"date": "2013-02-01", "description": "Fee", "debit": "1", "balance": "199"}
    pred = _pred(transactions=[GT["transactions"][0], extra, GT["transactions"][2]])
    tx = score_document(GT, pred).transactions
    assert tx.pairs == [(0, 0), (2, 2)]
    report = aggregate([score_document(GT, pred)])["transactions"]
    assert report["row_precision"] == round(2 / 3, 4)
    assert report["row_recall"] == round(2 / 3, 4)


def test_reversed_prediction_order_is_aligned():
    pred_rows = list(reversed(GT["transactions"]))
    assert align_rows(GT["transactions"], pred_rows) == [(0, 2), (1, 1), (2, 0)]


def test_misclassified_statement_scores_fields_as_missing():
    result = score_document(GT, {"image": "s.jpg", "category": "invoice"})
    assert not result.category_correct
    assert not any(f.correct for f in result.fields if f.gt is not None)
    assert result.transactions.pairs == []


def test_non_statement_scores_classification_only():
    gt = {"image": "r.png", "category": "receipt"}
    result = score_document(gt, {"image": "r.png", "category": "receipt"})
    assert result.category_correct and result.fields == [] and result.transactions is None


def test_gate_metrics():
    pred = _pred(fields={**GT["fields"], "balance": "999", "deposit_amount": "1"},
                 needs_review=["balance", "owner_name"])
    gate = aggregate([score_document(GT, pred)])["gate"]
    assert gate["caught_errors"] == 1  # balance: wrong and flagged
    assert gate["false_pass"] == 1  # deposit_amount: wrong and not flagged
    assert gate["unneeded_review"] == 1  # owner_name: right but flagged


def test_report_rendering():
    results = [
        score_document(GT, _pred()),
        score_document({"image": "p.jpg", "category": "passport"},
                       {"image": "p.jpg", "category": "others"}),
    ]
    report = aggregate(results)
    assert report["classification"]["accuracy"] == 0.5
    assert report["classification"]["confusion"]["passport"] == {"others": 1}
    assert "## Transactions" in to_markdown(report)
    assert document_details(results[0])["wrong"] == []


def test_quality_slices_keep_flagged_documents_in_all():
    dirty = {**copy.deepcopy(GT), "image": "d.jpg",
             "meta": {"quality_flags": ["balance_mismatch"], "expected_review": True}}
    wrong = _pred(image="d.jpg", fields={**GT["fields"], "balance": "1"})
    report = aggregate([score_document(GT, _pred()), score_document(dirty, wrong)])
    slices = report["slices"]
    assert slices["all"]["documents"] == 2
    assert slices["clean"] == {**slices["clean"], "documents": 1, "field_accuracy": 1.0}
    assert slices["balance_mismatch"]["documents"] == 1
    assert slices["balance_mismatch"]["field_accuracy"] == 0.8


def test_document_routing():
    def doc(image, expected):
        return {**copy.deepcopy(GT), "image": image, "meta": {"expected_review": expected}}

    results = [
        score_document(doc("a", True), _pred(image="a", needs_review=["balance"])),
        score_document(doc("b", True), _pred(image="b", needs_review=[])),
        score_document(doc("c", False), _pred(image="c", needs_review=["owner_name"])),
        score_document(doc("d", False), _pred(image="d")),  # no gate output: not judged
    ]
    gate = aggregate(results)["document_gate"]
    assert gate == {"documents": 3, "caught": 1, "missed": ["b"], "over_review": ["c"]}
    assert "## Document routing" in to_markdown(aggregate(results))


def test_row_type_is_scored_but_does_not_drive_pairing():
    gt = copy.deepcopy(GT)
    gt["transactions"].insert(0, {"row_type": "opening", "date": None,
                                  "description": "Balance B/F", "balance": "100.00"})
    pred = copy.deepcopy(gt)
    pred["transactions"][0]["row_type"] = "transaction"  # read as an ordinary row
    result = score_document(gt, pred)
    assert result.transactions.pairs == [(0, 0), (1, 1), (2, 2), (3, 3)]
    wrong = [c.path for c in result.transactions.cells if not c.correct]
    assert wrong == ["transactions[0].row_type"]
    # Rows without row_type count as ordinary transactions.
    assert all(c.correct for c in score_document(GT, _pred()).transactions.cells)


def test_extra_rows_are_counted_in_the_gate():
    footer = {"date": None, "description": "Correspondence", "debit": None, "credit": None,
              "balance": None}
    passed = _pred(transactions=[*GT["transactions"], footer], needs_review=[])
    reviewed = _pred(transactions=[*GT["transactions"], footer],
                     needs_review=["transactions[3].description"])
    gate = aggregate([score_document(GT, passed)])["gate"]
    assert (gate["extra_rows"], gate["extra_rows_passed"]) == (1, 1)
    gate = aggregate([score_document(GT, reviewed)])["gate"]
    assert (gate["extra_rows"], gate["extra_rows_passed"]) == (1, 0)
    assert "Extra rows (in the prediction only): 1" in to_markdown(
        aggregate([score_document(GT, reviewed)]))


def test_comparison_against_an_earlier_run():
    flagged = ["balance", "owner_name"]
    base = aggregate([score_document(GT, _pred(
        fields={**GT["fields"], "balance": "999", "deposit_amount": "1"}, needs_review=flagged,
    ))])
    cur = aggregate([score_document(GT, _pred(needs_review=flagged))])
    rows = {r["metric"]: r for r in compare_reports(base, cur)}
    assert rows["field: balance"] == {
        "metric": "field: balance", "base": 0.0, "current": 1.0, "delta": 1.0,
        "verdict": "better", "lower_is_better": False,
    }
    assert rows["gate: false passes"]["verdict"] == "better"  # 1 -> 0, lower is better
    assert rows["gate: unneeded reviews"]["verdict"] == "worse"  # 1 -> 2
    assert rows["row recall"]["verdict"] == "same"

    text = comparison_markdown("first", base, "second", cur)
    assert "## Compared with `first`" in text
    assert "Worse: gate: unneeded reviews" in text
    assert "```text" in text  # accuracy bar chart
    assert to_markdown(cur, text).index("## Compared") < to_markdown(cur, text).index(
        "## Classification")


def test_run_times_table():
    from docflow.evals.scoring import run_times_markdown

    times = {
        "api_called": ["2026-12-20T17:49:32+09:00", "2026-12-20T17:50:45+09:00"],
        "predictions_built": "2026-12-20T17:50:48+09:00",
        "scored": "2026-12-21T09:00:00+09:00",
    }
    text = run_times_markdown(times)
    assert "| When | UTC+09:00 |" in text
    assert "| API called | 2026-12-20 17:49:32 – 17:50:45 |" in text
    assert "| Scored | 2026-12-21 09:00:00 |" in text
    assert "unknown" in run_times_markdown({**times, "api_called": None})
    report = aggregate([score_document(GT, _pred())])
    assert "| When |" in to_markdown({**report, "run_times": times})
