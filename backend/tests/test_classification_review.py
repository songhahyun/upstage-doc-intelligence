"""M2: classification after upload (F2) and classification review (F5), through the API.

Exit criterion: low-confidence documents reach the queue and resume after labeling.
All Upstage calls are mocked (tests/conftest.py).
"""
from __future__ import annotations

import threading

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from docflow.main import create_app
from docflow.pipeline.states import DocumentStatus as S
from docflow.storage.models import ApiCall, Document, ReviewTask
from tests.conftest import classify_says, png, recorded


@pytest.fixture
def extractions(app, monkeypatch) -> list[str]:
    """Document ids handed to extraction (M3), in call order."""
    calls: list[str] = []
    monkeypatch.setattr(app.state.pipeline, "start_extraction", calls.append)
    return calls


def classify_returns(upstage, response: httpx.Response) -> None:
    upstage.routes["classify"].mock(return_value=response)


def upload_one(client, name: str = "a.png", data: bytes | None = None) -> dict:
    batch = client.post("/api/batches").json()["id"]
    res = client.post(
        f"/api/batches/{batch}/documents",
        files=[("files", (name, data or png(name), "application/octet-stream"))],
    )
    assert res.status_code == 201, res.text
    doc = res.json()["documents"][0]
    return client.get(f"/api/documents/{doc['id']}").json()  # after background classification


def pending_tasks(client, **params) -> list[dict]:
    res = client.get("/api/review/tasks", params={"status": "pending", **params})
    assert res.status_code == 200, res.text
    return res.json()


def decide(client, task_id: str, label: str):
    return client.post(f"/api/review/tasks/{task_id}/classification", json={"label": label})


def api_calls(app, document_id: str) -> list[ApiCall]:
    with app.state.session_factory() as session:
        stmt = select(ApiCall).where(ApiCall.document_id == document_id).order_by(ApiCall.id)
        return list(session.scalars(stmt))


# --- automatic routing ------------------------------------------------------


def test_confident_bank_statement_goes_straight_to_extraction(client, app, upstage, extractions):
    classify_returns(upstage, recorded("classify_bank_statement"))
    doc = upload_one(client)
    assert doc["status"] == S.EXTRACTING
    assert doc["classification"] == {
        "label_model": "bank_statement",
        "confidence": 0.99,
        "label_final": "bank_statement",
        "label_source": "model",
    }
    assert doc["pending_review_task_id"] is None
    assert extractions == [doc["id"]]
    assert pending_tasks(client) == []

    [call] = api_calls(app, doc["id"])
    assert (call.provider, call.endpoint, call.status, call.http_status) == (
        "upstage",
        "document-classify",
        "success",
        200,
    )
    assert call.batch_id == doc["batch_id"]
    assert (call.pages_billed, call.input_tokens, call.output_tokens) == (1, 1852, 61)


def test_confident_other_label_ends_unsupported(client, upstage, extractions):
    classify_returns(upstage, classify_says("passport", 0.97))
    doc = upload_one(client)
    assert doc["status"] == S.DONE_UNSUPPORTED
    assert doc["classification"]["label_final"] == "passport"
    assert extractions == []
    assert pending_tasks(client) == []


@pytest.mark.parametrize(
    ("response", "reasons"),
    [
        (classify_says("bank_statement", 0.58), ["low_confidence"]),
        (recorded("classify_others"), ["others"]),
        (classify_says("contract", 0.99), ["unknown_label"]),
        (classify_says("receipt", None), ["missing_confidence"]),
        (recorded("classify_no_text"), ["no_text"]),
    ],
    ids=["low-confidence", "others", "unknown-label", "no-confidence", "no-text"],
)
def test_uncertain_results_reach_the_review_queue(client, upstage, extractions, response, reasons):
    classify_returns(upstage, response)
    doc = upload_one(client)
    assert doc["status"] == S.CLASSIFICATION_REVIEW
    assert (doc["classification"] or {}).get("label_final") is None
    assert extractions == []

    [task] = pending_tasks(client)
    assert task["type"] == "classification"
    assert task["status"] == "pending"
    assert task["reasons"] == reasons
    assert task["document"]["id"] == doc["id"]
    assert doc["pending_review_task_id"] == task["id"]
    assert client.get(f"/api/review/tasks/{task['id']}").json() == task


def test_no_text_response_counts_as_a_successful_call(client, app, upstage):
    classify_returns(upstage, recorded("classify_no_text"))
    doc = upload_one(client)
    [call] = api_calls(app, doc["id"])
    assert (call.status, call.http_status, call.pages_billed) == ("success", 400, None)
    assert doc["classification"] is None  # no label, no confidence


# --- resolving review -------------------------------------------------------


def review_doc(client, upstage) -> tuple[dict, dict]:
    classify_returns(upstage, classify_says("bank_statement", 0.58))
    doc = upload_one(client)
    [task] = pending_tasks(client)
    return doc, task


def test_relabel_to_bank_statement_resumes_extraction_exactly_once(client, upstage, extractions):
    doc, task = review_doc(client, upstage)

    res = decide(client, task["id"], "bank_statement")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["document_status"] == S.EXTRACTING
    assert body["task"]["status"] == "resolved"
    assert body["task"]["resolved_at"] is not None
    assert body["task"]["document"]["classification"] == {
        "label_model": "bank_statement",
        "confidence": 0.58,
        "label_final": "bank_statement",
        "label_source": "human",
    }
    assert extractions == [doc["id"]]

    # A second submission is refused and does not start extraction again.
    assert decide(client, task["id"], "bank_statement").status_code == 409
    assert decide(client, task["id"], "invoice").status_code == 409
    assert extractions == [doc["id"]]

    # The task leaves the pending queue but stays visible as resolved.
    assert pending_tasks(client) == []
    resolved = client.get("/api/review/tasks", params={"status": "resolved"}).json()
    assert [t["id"] for t in resolved] == [task["id"]]
    assert client.get(f"/api/documents/{doc['id']}").json()["status"] == S.EXTRACTING


@pytest.mark.parametrize("label", ["invoice", "receipt", "passport", "others"])
def test_relabel_to_anything_else_ends_unsupported(client, upstage, extractions, label):
    doc, task = review_doc(client, upstage)
    res = decide(client, task["id"], label)
    assert res.status_code == 200, res.text
    assert res.json()["document_status"] == S.DONE_UNSUPPORTED
    detail = client.get(f"/api/documents/{doc['id']}").json()
    assert detail["status"] == S.DONE_UNSUPPORTED
    assert detail["classification"]["label_final"] == label
    assert detail["classification"]["label_source"] == "human"
    assert detail["pending_review_task_id"] is None
    assert extractions == []


def test_concurrent_decisions_resume_once(app, client, upstage, extractions):
    _, task = review_doc(client, upstage)
    barrier = threading.Barrier(4)
    codes: list[int] = []

    def worker() -> None:
        with TestClient(app) as c:
            barrier.wait()
            codes.append(decide(c, task["id"], "bank_statement").status_code)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 409, 409, 409]
    assert len(extractions) == 1


@pytest.mark.parametrize("label", ["contract", "BANK_STATEMENT", ""])
def test_unknown_label_is_rejected(client, upstage, label):
    _, task = review_doc(client, upstage)
    assert decide(client, task["id"], label).status_code == 422
    assert len(pending_tasks(client)) == 1


def test_unknown_task_is_404(client):
    assert client.get("/api/review/tasks/r_missing").status_code == 404
    assert decide(client, "r_missing", "invoice").status_code == 404


def test_extraction_task_cannot_be_resolved_as_classification(client, app, upstage):
    _, task = review_doc(client, upstage)
    with app.state.session_factory() as session:
        session.get(ReviewTask, task["id"]).type = "extraction"
        session.commit()
    assert decide(client, task["id"], "invoice").status_code == 409


# --- queue filters ----------------------------------------------------------


def test_queue_filters_by_type_status_and_batch(client, upstage):
    classify_returns(upstage, classify_says("receipt", 0.4))
    first = upload_one(client, "a.png")
    second = upload_one(client, "b.png")

    assert len(pending_tasks(client)) == 2
    assert len(pending_tasks(client, type="classification")) == 2
    assert pending_tasks(client, type="extraction") == []
    only_first = pending_tasks(client, batch_id=first["batch_id"])
    assert [t["document"]["id"] for t in only_first] == [first["id"]]

    decide(client, pending_tasks(client, batch_id=second["batch_id"])[0]["id"], "receipt")
    all_tasks = client.get("/api/review/tasks").json()
    assert sorted(t["status"] for t in all_tasks) == ["pending", "resolved"]
    assert client.get("/api/review/tasks", params={"type": "other"}).status_code == 422


# --- failures and retry -----------------------------------------------------


def test_api_error_fails_the_document_and_retry_resumes_it(client, app, upstage, extractions):
    classify_returns(upstage, httpx.Response(401, json={"error": {"message": "bad key"}}))
    doc = upload_one(client)
    assert doc["status"] == S.FAILED
    assert (doc["failed_stage"], doc["error_code"]) == ("classify", "classify_http_401")
    assert [c.status for c in api_calls(app, doc["id"])] == ["error"]

    classify_returns(upstage, recorded("classify_bank_statement"))
    res = client.post(f"/api/documents/{doc['id']}/retry")
    assert res.status_code == 202, res.text
    assert res.json() == {"document_id": doc["id"], "status": S.CLASSIFYING}

    detail = client.get(f"/api/documents/{doc['id']}").json()
    assert detail["status"] == S.EXTRACTING
    assert (detail["failed_stage"], detail["error_code"]) == (None, None)
    assert extractions == [doc["id"]]
    assert [c.status for c in api_calls(app, doc["id"])] == ["error", "success"]

    assert client.post(f"/api/documents/{doc['id']}/retry").status_code == 409
    assert client.post("/api/documents/d_missing/retry").status_code == 404


def test_every_retry_attempt_is_recorded(client, app, upstage):
    upstage.routes["classify"].mock(
        side_effect=[httpx.Response(503), httpx.Response(429), classify_says("invoice")]
    )
    doc = upload_one(client)
    assert doc["status"] == S.DONE_UNSUPPORTED
    calls = api_calls(app, doc["id"])
    assert [(c.attempt, c.status, c.http_status) for c in calls] == [
        (1, "error", 503),
        (2, "error", 429),
        (3, "success", 200),
    ]


def test_missing_api_key_fails_without_calling_the_api(settings, upstage):
    settings.upstage_api_key = ""
    with TestClient(create_app(settings)) as c:
        doc = upload_one(c)
    assert (doc["status"], doc["error_code"]) == (S.FAILED, "missing_api_key")
    assert upstage.routes["classify"].call_count == 0


def test_missing_image_fails_the_document(client, app, upstage):
    doc = upload_one(client)  # default mock: receipt
    with app.state.session_factory() as session:
        d = session.get(Document, doc["id"])
        app.state.blobs.delete(d.blob_path)
        d.status, d.failed_stage = S.FAILED, "classify"
        session.commit()
    client.post(f"/api/documents/{doc['id']}/retry")
    detail = client.get(f"/api/documents/{doc['id']}").json()
    assert (detail["status"], detail["error_code"]) == (S.FAILED, "image_missing")


def test_unexpected_error_does_not_leave_the_document_running(client, app, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(app.state.pipeline.classifier, "classify", boom)
    doc = upload_one(client)
    assert (doc["status"], doc["failed_stage"], doc["error_code"]) == (
        S.FAILED,
        "classify",
        "internal_error",
    )


# --- batches ------------------------------------------------------------------


def test_every_new_file_in_a_batch_is_classified_once(client, upstage):
    batch = client.post("/api/batches").json()["id"]
    files = [png(f"f{i}") for i in range(5)]
    res = client.post(
        f"/api/batches/{batch}/documents",
        files=[("files", (f"f{i}.png", d, "application/octet-stream")) for i, d in enumerate(files)],
    )
    assert res.status_code == 201
    assert upstage.routes["classify"].call_count == 5
    counts = client.get(f"/api/batches/{batch}").json()["status_counts"]
    assert counts == {S.DONE_UNSUPPORTED: 5}
