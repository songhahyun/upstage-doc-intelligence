"""M3: extraction and gate after classification, through the API (all Upstage calls mocked)."""
from __future__ import annotations

import json
import logging

import httpx
import pytest
from sqlalchemy import select

from docflow.pipeline.states import DocumentStatus as S
from docflow.pipeline.steps import gate as gate_step
from docflow.storage.blob_store import extraction_key
from docflow.storage.models import ApiCall
from docflow.storage.repositories import extracted_fields_repo
from tests.conftest import classify_says, png, recorded


@pytest.fixture(autouse=True)
def bank_statement(upstage) -> None:
    upstage.routes["classify"].mock(return_value=recorded("classify_bank_statement"))


def use_statement(upstage, name: str) -> None:
    for kind in ("ocr", "extract"):
        upstage.routes[kind].mock(return_value=recorded(f"{kind}_{name}"))


def upload(client, *names: str) -> list[dict]:
    files = [("files", (n, png(n), "application/octet-stream")) for n in names or ("a.png",)]
    res = client.post("/api/batches", files=files)
    assert res.status_code == 201, res.text
    ids = [d["id"] for d in res.json()["documents"]]
    return [client.get(f"/api/documents/{i}").json() for i in ids]


def stored_fields(app, document_id: str):
    with app.state.session_factory() as session:
        return extracted_fields_repo.list_for_document(session, document_id)


def calls(app, document_id: str) -> list[tuple]:
    with app.state.session_factory() as session:
        stmt = select(ApiCall).where(ApiCall.document_id == document_id).order_by(ApiCall.id)
        return [(c.endpoint, c.status, c.mode, c.pages_billed) for c in session.scalars(stmt)]


def pending(client) -> list[dict]:
    return client.get("/api/review/tasks", params={"status": "pending"}).json()


def personal_values(name: str) -> list[str]:
    content = recorded(f"extract_{name}").json()["choices"][0]["message"]["content"]
    fields = json.loads(content)
    return [fields["owner_name"], fields["account_number"]]


def test_consistent_statement_is_auto_approved(client, app):
    [doc] = upload(client)
    assert doc["status"] == S.AUTO_APPROVED
    assert pending(client) == []
    assert calls(app, doc["id"]) == [
        ("document-classify", "success", None, 1),
        ("document-ocr", "success", None, 1),
        ("information-extract", "success", "standard", 1),
    ]

    rows = stored_fields(app, doc["id"])
    assert len(rows) == 5 + 15 * 6
    assert not any(r.needs_review or r.human_edited for r in rows)
    balance = next(r for r in rows if r.scope == "document" and r.field_name == "balance")
    assert (balance.value_display, balance.ie_confidence, balance.grounded) == (
        "€ 3,100,000,000.00", "high", True,
    )
    assert balance.ocr_confidence >= 0.9
    assert balance.bbox_json["page"] == 1 and len(balance.bbox_json["boxes"][0]) == 4
    blank = next(r for r in rows if r.row_index == 0 and r.field_name == "debit")
    assert (blank.value_display, blank.bbox_json, blank.grounded) == ("", None, None)


def test_inconsistent_statement_reaches_the_review_queue(client, app, upstage):
    use_statement(upstage, "inconsistent")
    [doc] = upload(client)
    assert doc["status"] == S.EXTRACTION_REVIEW
    [task] = pending(client)
    assert (task["type"], task["id"]) == ("extraction", doc["pending_review_task_id"])
    assert "required_missing" in task["reasons"] and "row_structure" in task["reasons"]

    flagged = {
        (r.row_index, r.field_name): [f["code"] for f in r.validation_flags_json]
        for r in stored_fields(app, doc["id"]) if r.needs_review
    }
    assert flagged[(None, "balance")] == ["required_missing"]
    assert flagged[(11, "description")] == ["row_structure"]
    # Extraction tasks cannot be closed through the classification endpoint.
    url = f"/api/review/tasks/{task['id']}/classification"
    assert client.post(url, json={"label": "invoice"}).status_code == 409


@pytest.mark.parametrize("name", ["consistent", "inconsistent"])
def test_raw_personal_data_stays_out_of_the_database_and_logs(
    client, app, settings, upstage, caplog, name
):
    caplog.set_level(logging.DEBUG)
    use_statement(upstage, name)
    [doc] = upload(client)
    owner, account = personal_values(name)
    rows = {r.field_name: r for r in stored_fields(app, doc["id"]) if r.scope == "document"}
    assert rows["owner_name"].is_pii and rows["account_number"].is_pii
    assert rows["account_number"].value_display == "****" + account[-4:]

    database = settings.database_url.removeprefix("sqlite:///")
    with open(database, "rb") as fh:
        stored = fh.read()
    for value in (owner, account):
        assert value.encode() not in stored
        assert value not in caplog.text
        assert value.encode() in app.state.blobs.get(extraction_key(doc["id"]))


def test_human_label_starts_extraction(client, upstage):
    upstage.routes["classify"].mock(return_value=classify_says("bank_statement", 0.5))
    [doc] = upload(client)
    assert upstage.routes["ocr"].call_count == 0
    url = f"/api/review/tasks/{doc['pending_review_task_id']}/classification"
    assert client.post(url, json={"label": "bank_statement"}).status_code == 200
    assert client.get(f"/api/documents/{doc['id']}").json()["status"] == S.AUTO_APPROVED
    assert upstage.routes["extract"].call_count == 1


def test_other_labels_make_no_extraction_call(client, upstage):
    upstage.routes["classify"].mock(return_value=classify_says("invoice"))
    [doc] = upload(client)
    assert doc["status"] == S.DONE_UNSUPPORTED
    assert upstage.routes["ocr"].call_count == upstage.routes["extract"].call_count == 0


def test_ocr_failure_costs_no_extraction_call(client, app, upstage):
    upstage.routes["ocr"].mock(return_value=httpx.Response(400))
    [doc] = upload(client)
    assert (doc["status"], doc["failed_stage"], doc["error_code"]) == (
        S.FAILED, "extract", "ocr_http_400",
    )
    assert upstage.routes["extract"].call_count == 0
    assert stored_fields(app, doc["id"]) == []


def test_failed_extraction_can_be_retried(client, app, upstage):
    upstage.routes["extract"].mock(return_value=httpx.Response(401))
    [doc] = upload(client)
    assert (doc["status"], doc["error_code"]) == (S.FAILED, "extract_http_401")

    use_statement(upstage, "consistent")
    res = client.post(f"/api/documents/{doc['id']}/retry")
    assert res.json()["status"] == S.EXTRACTING
    detail = client.get(f"/api/documents/{doc['id']}").json()
    assert (detail["status"], detail["failed_stage"]) == (S.AUTO_APPROVED, None)
    assert upstage.routes["classify"].call_count == 1  # resumes at the failed stage
    assert len(stored_fields(app, doc["id"])) == 95


def test_gate_crash_fails_the_document_and_keeps_the_paid_calls(client, app, monkeypatch, caplog):
    secret = "SECRET-VALUE"  # a traceback shows source lines, so not a literal in boom()

    def boom(*_args, **_kwargs):
        raise RuntimeError(secret)

    monkeypatch.setattr(gate_step, "evaluate", boom)
    [doc] = upload(client)
    assert (doc["status"], doc["failed_stage"], doc["error_code"]) == (
        S.FAILED, "extract", "internal_error",
    )
    assert len(calls(app, doc["id"])) == 3
    assert "RuntimeError" in caplog.text and secret not in caplog.text


def test_a_batch_is_extracted_once_per_document(client, upstage):
    docs = upload(client, *[f"{i}.png" for i in range(5)])
    assert {d["status"] for d in docs} == {S.AUTO_APPROVED}
    assert upstage.routes["ocr"].call_count == upstage.routes["extract"].call_count == 5
