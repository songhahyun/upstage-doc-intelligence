"""M4: extraction review (F5) through the API: detail, check, confirm, discard.

The statement is the recorded, anonymized `inconsistent` one. All Upstage calls are mocked.
"""
from __future__ import annotations

import copy
import json
import logging
import threading
from datetime import timedelta

import pytest

from docflow.pipeline.states import DocumentStatus as S
from docflow.storage.blob_store import confirmed_key, extraction_key
from docflow.storage.models import Document, utcnow
from docflow.storage.repositories import extracted_fields_repo
from tests.conftest import classify_says, png, recorded


@pytest.fixture
def task(client, upstage) -> dict:
    """A pending extraction task, as GET /review/tasks/{id} returns it."""
    return upload_for_review(client, upstage)


def upload_for_review(client, upstage, name: str = "a.png") -> dict:
    upstage.routes["classify"].mock(return_value=recorded("classify_bank_statement"))
    for kind in ("ocr", "extract"):
        upstage.routes[kind].mock(return_value=recorded(f"{kind}_inconsistent"))
    files = [("files", (name, png(name), "application/octet-stream"))]
    doc_id = client.post("/api/batches", files=files).json()["documents"][0]["id"]
    doc = client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == S.EXTRACTION_REVIEW
    return detail(client, doc["pending_review_task_id"])


def detail(client, task_id: str) -> dict:
    res = client.get(f"/api/review/tasks/{task_id}")
    assert res.status_code == 200, res.text
    return res.json()


def as_extracted(task: dict) -> dict:
    """The submission of a reviewer who changed nothing."""
    extraction = task["extraction"]
    return {
        "fields": {f["name"]: f["value"] for f in extraction["fields"]},
        "rows": [
            {"source_row": r["index"], **{c["name"]: c["value"] for c in r["cells"]}}
            for r in extraction["rows"]
        ],
    }


def corrected(task: dict) -> dict:
    """What is printed on the page: no rule fails."""
    values = as_extracted(task)
    values["fields"] |= {"balance": "502,941,139", "deposit_amount": "114,000,560"}
    rows = values["rows"]
    for i in (1, 4, 5):
        rows[i]["credit"] = ""
    rows[2]["date"] = "9 Sept."
    rows[9]["balance"] = rows[10]["balance"] = "502,941,139"
    del rows[11]  # a page footer read as a row
    return values


def send(client, task: dict, action: str, values: dict | None = None):
    body = {"action": action} | ({"values": values} if values is not None else {})
    return client.post(f"/api/review/tasks/{task['id']}/extraction", json=body)


def status_of(client, task: dict) -> str:
    return client.get(f"/api/documents/{task['document']['id']}").json()["status"]


def stored(app, task: dict) -> dict:
    with app.state.session_factory() as session:
        rows = extracted_fields_repo.list_for_document(session, task["document"]["id"])
        return {(r.row_index, r.field_name): r for r in rows}


def confirmed(app, task: dict) -> dict | None:
    data = app.state.blobs.get(confirmed_key(task["document"]["id"]))
    return json.loads(data) if data else None


def update_document(app, task: dict, **columns) -> None:
    with app.state.session_factory() as session:
        doc = session.get(Document, task["document"]["id"])
        for name, value in columns.items():
            setattr(doc, name, value)
        session.commit()


def issues(body: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for issue in body["check"]["issues"]:
        out.setdefault(issue["path"], []).append(issue["code"])
    return out


# --- task detail --------------------------------------------------------------


def test_detail_has_values_boxes_confidence_and_reasons(client, task):
    fields = {f["name"]: f for f in task["extraction"]["fields"]}
    assert fields["owner_name"]["value"] == "EMBER FALCON GRANITE"  # unmasked
    assert fields["owner_name"]["ie_confidence"] in ("high", "low")
    assert 0 < fields["owner_name"]["ocr_confidence"] <= 1
    assert fields["owner_name"]["page"] == 1
    assert all(len(b) == 4 and 0 <= min(b) <= max(b) <= 1 for b in fields["owner_name"]["boxes"])
    assert [f["code"] for f in fields["balance"]["flags"]] == ["required_missing"]
    assert fields["balance"]["boxes"] == []

    rows = task["extraction"]["rows"]
    assert [r["index"] for r in rows] == list(range(12))
    footer = {c["name"]: c for c in rows[11]["cells"]}
    assert [f["code"] for f in footer["description"]["flags"]] == ["row_structure"]


def test_a_carried_date_is_reported_as_not_printed(task):
    rows = task["extraction"]["rows"]
    dates = [next(c["value"] for c in r["cells"] if c["name"] == "date") for r in rows]
    assert [r["index"] for r in rows if r["date_carried"]] == [5, 6]
    assert (dates[4], dates[5], dates[6]) == ("21 Sept.", "", "")


def test_unmasked_values_are_not_cached_or_listed(client, task):
    res = client.get(f"/api/review/tasks/{task['id']}")
    assert res.headers["cache-control"] == "no-store"
    assert "EMBER FALCON GRANITE" not in client.get("/api/review/tasks").text


def test_a_waiting_statement_never_expires(client, app, task):
    update_document(app, task, blob_expires_at=utcnow() - timedelta(days=30))
    late = detail(client, task["id"])
    assert late["extraction"] == task["extraction"]
    assert late["document"]["has_image"] is True
    image = f"/api/documents/{task['document']['id']}/image"
    assert client.get(image).status_code == 200
    # Uploading the file again still points at the waiting document.
    files = [("files", ("again.png", png("a.png"), "application/octet-stream"))]
    again = client.post("/api/batches", files=files).json()["documents"][0]
    assert again["status"] == S.DUPLICATE_FILE

    assert send(client, late, "confirm", corrected(late)).status_code == 200
    assert status_of(client, task) == S.CONFIRMED
    assert client.get(image).status_code == 404  # decided: the lifetime applies again


def test_missing_values_cannot_be_read_or_confirmed(client, app, task):
    values = corrected(task)
    app.state.blobs.delete(extraction_key(task["document"]["id"]))
    assert detail(client, task["id"])["extraction"] is None
    assert send(client, task, "confirm", values).status_code == 409
    assert status_of(client, task) == S.EXTRACTION_REVIEW


# --- check --------------------------------------------------------------------


def test_check_reports_problems_and_saves_nothing(client, app, task):
    res = send(client, task, "check", as_extracted(task))
    assert res.status_code == 200, res.text
    found = issues(res.json())
    assert found["balance"] == ["required_missing"]
    assert found["transactions[1].credit"] == ["invalid_format"]
    assert found["transactions[11].description"] == ["row_structure"]
    blocking = {i["code"] for i in res.json()["check"]["issues"] if i["blocking"]}
    assert blocking == {"invalid_format"}

    assert status_of(client, task) == S.EXTRACTION_REVIEW
    assert detail(client, task["id"]) == task
    assert confirmed(app, task) is None


def test_check_passes_on_corrected_values(client, task):
    check = send(client, task, "check", corrected(task)).json()["check"]
    assert check == {"issues": [], "balances_checked": 10, "date_order_unclear": False}


def test_issue_paths_count_the_submitted_rows(client, task):
    values = corrected(task)
    del values["rows"][0]
    values["rows"][1]["date"] = "31 Feb"  # extracted row 2
    assert issues(send(client, task, "check", values).json()) == {
        "transactions[1].date": ["invalid_format"]
    }


def test_mismatches_say_what_was_expected(client, task):
    values = corrected(task)
    values["fields"] |= {"balance": "502,941,100", "deposit_amount": "114,000,000"}
    values["rows"][9]["balance"] = "502,941,139.50"
    found = send(client, task, "check", values).json()["check"]["issues"]
    assert {i["path"]: i["detail"] for i in found} == {
        "transactions[9].balance": "expected 502,941,139, difference +0.50",
        "transactions[10].balance": "expected 502,941,139.50, difference -0.50",
        "balance": "last transaction has 502,941,139.50, difference -39.50",
        "deposit_amount": "credits add up to 114,000,560, difference -560",
    }


# --- confirm ------------------------------------------------------------------


def test_confirm_replaces_the_model_values(client, app, task):
    res = send(client, task, "confirm", corrected(task))
    assert res.status_code == 200, res.text
    assert res.json()["document_status"] == status_of(client, task) == S.CONFIRMED

    rows = stored(app, task)
    assert rows[None, "balance"].value_display == "502,941,139"
    assert rows[9, "balance"].value_display == "502,941,139"
    kept = confirmed(app, task)
    assert kept["fields"]["owner_name"] == "EMBER FALCON GRANITE"  # for the account key (M5)
    assert len(kept["rows"]) == 11
    assert kept["rows"][5]["date"] == "21 Sept."  # carried down again


def test_confirm_marks_only_changed_values_as_edited(client, app, task):
    send(client, task, "confirm", corrected(task))
    rows = stored(app, task)
    assert {key for key, r in rows.items() if r.human_edited} == {
        (None, "balance"), (None, "deposit_amount"),
        (1, "credit"), (4, "credit"), (5, "credit"),
        (2, "date"), (9, "balance"), (10, "balance"),
        (11, "row_type"), (11, "description"),  # the removed row
    }
    assert all(r.reviewed_at is not None for r in rows.values())
    # Why each value was shown stays on record for the correction rate (F9).
    assert rows[None, "balance"].needs_review
    assert rows[None, "balance"].validation_flags_json[0]["code"] == "required_missing"


def test_a_corrected_date_reaches_the_rows_below_it(client, app, task):
    values = corrected(task)
    values["rows"][4]["date"] = "22 Sept."
    send(client, task, "confirm", values)
    rows = stored(app, task)
    assert [rows[i, "date"].value_display for i in (4, 5, 6)] == ["22 Sept."] * 3
    assert [rows[i, "date"].human_edited for i in (4, 5, 6)] == [True, False, False]


def test_the_reviewer_settles_an_unclear_date_order(client, app, task):
    values = corrected(task)
    for row, date in zip(values["rows"], ["01/05/2018", "02/05/2018", "03/05/2018"], strict=False):
        row["date"] = date
    for row in values["rows"][3:]:
        row["date"] = ""
    check = send(client, task, "check", values).json()["check"]
    assert check["date_order_unclear"]
    assert [i["detail"] for i in check["issues"]] == ["day and month order unclear"] * 2
    assert send(client, task, "confirm", values).status_code == 422

    res = send(client, task, "confirm", values | {"dayfirst": True})
    assert res.status_code == 200, res.text
    assert res.json()["check"] == {
        "issues": [], "balances_checked": 10, "date_order_unclear": False,
    }
    assert confirmed(app, task)["dayfirst"] is True


def test_removed_and_added_rows(client, app, task):
    values = corrected(task)
    added = copy.deepcopy(values["rows"][3]) | {"source_row": None, "description": "ADDED"}
    values["rows"].insert(4, added)
    assert send(client, task, "confirm", values).status_code == 200
    rows = stored(app, task)
    assert rows[11, "description"].value_display == ""  # removed
    assert rows[12, "description"].value_display == "ADDED"  # after the extracted rows
    assert rows[12, "description"].human_edited and not rows[12, "description"].needs_review
    assert [r["description"] for r in confirmed(app, task)["rows"]].index("ADDED") == 4


def test_the_reviewers_row_type_wins(client, app, task):
    values = corrected(task)
    values["rows"][0]["row_type"] = "transaction"  # labelled "Start balance"
    assert send(client, task, "confirm", values).status_code == 200
    assert confirmed(app, task)["rows"][0]["row_type"] == "transaction"


@pytest.mark.parametrize(
    ("row", "name", "value"),
    [(None, "deposit_amount", "-5"), (None, "account_number", "abc"), (None, "owner_name", "123"),
     (2, "date", "31 Feb"), (3, "credit", "82 and 90"), (3, "debit", "-1")],
)
def test_invalid_format_blocks_confirmation(client, app, task, row, name, value):
    values = corrected(task)
    (values["fields"] if row is None else values["rows"][row])[name] = value
    res = send(client, task, "confirm", values)
    assert res.status_code == 422
    path = name if row is None else f"transactions[{row}].{name}"
    assert "invalid_format" in issues(res.json())[path]
    assert res.json()["message"]
    assert status_of(client, task) == S.EXTRACTION_REVIEW
    assert confirmed(app, task) is None
    assert not any(r.human_edited or r.reviewed_at for r in stored(app, task).values())


def test_other_rules_warn_but_do_not_block(client, task):
    values = corrected(task)
    values["fields"] |= {"balance": "", "deposit_amount": "1"}
    values["rows"][3]["balance"] = "1"
    res = send(client, task, "confirm", values)
    assert res.status_code == 200, res.text
    codes = {c for found in issues(res.json()).values() for c in found}
    assert codes == {"required_missing", "deposit_total_mismatch", "balance_mismatch"}


@pytest.mark.parametrize("case", ["unknown row", "row twice", "missing field", "row type", "extra"])
def test_malformed_submissions_are_rejected(client, task, case):
    values = corrected(task)
    if case == "unknown row":
        values["rows"][0]["source_row"] = 99
    elif case == "row twice":
        values["rows"][0]["source_row"] = 1
    elif case == "missing field":
        del values["fields"]["bank_name"]
    elif case == "row type":
        values["rows"][0]["row_type"] = "footer"
    else:
        values["rows"][0]["note"] = "x"
    assert send(client, task, "confirm", values).status_code == 422
    assert status_of(client, task) == S.EXTRACTION_REVIEW


def test_a_decided_task_is_closed(client, task):
    values = corrected(task)
    assert send(client, task, "confirm", values).status_code == 200
    for action in ("check", "confirm"):
        assert send(client, task, action, values).status_code == 409
    assert send(client, task, "discard").status_code == 409
    assert client.get("/api/review/tasks", params={"status": "pending"}).json() == []
    closed = detail(client, task["id"])
    assert (closed["status"], closed["extraction"]) == ("resolved", None)


def test_concurrent_confirmations_save_once(client, app, task):
    values = [corrected(task) for _ in range(4)]
    for i, v in enumerate(values):
        v["fields"]["bank_name"] = f"BANK {i}"
    barrier = threading.Barrier(4)
    results: dict[int, int] = {}

    def worker(i: int) -> None:
        barrier.wait()
        results[i] = send(client, task, "confirm", values[i]).status_code

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results.values()) == [200, 409, 409, 409]
    winner = next(i for i, code in results.items() if code == 200)
    assert confirmed(app, task)["fields"]["bank_name"] == f"BANK {winner}"
    assert stored(app, task)[None, "bank_name"].value_display == f"BANK {winner}"


def test_wrong_task(client, upstage, task):
    values = corrected(task)
    assert send(client, {"id": "r_missing"}, "confirm", values).status_code == 404
    upstage.routes["classify"].mock(return_value=classify_says("receipt", 0.4))
    client.post("/api/batches", files=[("files", ("b.png", png("b"), "image/png"))])
    [other] = client.get("/api/review/tasks", params={"type": "classification"}).json()
    assert send(client, other, "confirm", values).status_code == 409


def test_corrected_personal_data_stays_out_of_the_database_and_logs(
    client, app, settings, task, caplog
):
    caplog.set_level(logging.DEBUG)
    values = corrected(task)
    values["fields"] |= {"owner_name": "ZELDA CORRECTED", "account_number": "4455667788"}
    assert send(client, task, "confirm", values).status_code == 200
    rows = stored(app, task)
    assert rows[None, "owner_name"].value_display == "Z**** C********"
    assert rows[None, "account_number"].value_display == "******7788"
    with open(settings.database_url.removeprefix("sqlite:///"), "rb") as fh:
        database = fh.read()
    for value in ("ZELDA CORRECTED", "4455667788"):
        assert value.encode() not in database
        assert value not in caplog.text
    assert confirmed(app, task)["fields"]["account_number"] == "4455667788"


# --- discard (the content duplicate itself is detected from M5 on) --------------


def test_discard_a_full_content_duplicate(client, app, task):
    update_document(app, task, duplicate_kind="content_full")
    assert detail(client, task["id"])["can_discard"] is True
    res = send(client, task, "discard")
    assert res.status_code == 200, res.text
    assert res.json() == {"document_status": S.DISCARDED_DUPLICATE, "check": None}
    assert status_of(client, task) == S.DISCARDED_DUPLICATE
    assert detail(client, task["id"])["status"] == "discarded"
    assert confirmed(app, task) is None


@pytest.mark.parametrize("kind", [None, "content_partial"])
def test_anything_else_cannot_be_discarded(client, app, task, kind):
    update_document(app, task, duplicate_kind=kind)
    assert detail(client, task["id"])["can_discard"] is False
    assert send(client, task, "discard").status_code == 409
    assert status_of(client, task) == S.EXTRACTION_REVIEW


def test_no_review_action_calls_upstage(client, upstage, task):
    before = {name: upstage.routes[name].call_count for name in ("classify", "ocr", "extract")}
    send(client, task, "check", corrected(task))
    send(client, task, "confirm", corrected(task))
    after = {name: upstage.routes[name].call_count for name in ("classify", "ocr", "extract")}
    assert before == after


def test_confirming_one_document_leaves_the_others(client, upstage):
    first = upload_for_review(client, upstage, "a.png")
    second = upload_for_review(client, upstage, "b.png")
    assert send(client, first, "confirm", corrected(first)).status_code == 200
    assert detail(client, second["id"]) == second
