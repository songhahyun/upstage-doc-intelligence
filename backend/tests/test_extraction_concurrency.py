"""M3: parallel documents, API rate limits and isolation between documents (mocked HTTP)."""
from __future__ import annotations

import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from docflow.clients.base import RateLimiter
from docflow.config import Settings
from docflow.main import create_app
from docflow.pipeline.states import DocumentStatus as S
from docflow.storage.models import Document
from docflow.storage.repositories import extracted_fields_repo
from tests.conftest import classify_says, png, recorded


@pytest.fixture(autouse=True)
def bank_statement(upstage) -> None:
    upstage.routes["classify"].mock(return_value=recorded("classify_bank_statement"))


def upload(client, count: int, prefix: str = "") -> tuple[str, list[str]]:
    names = [f"{prefix}{i}" for i in range(count)]
    files = [("files", (f"{n}.png", png(n), "application/octet-stream")) for n in names]
    body = client.post("/api/batches", files=files).json()
    return body["batch_id"], [d["id"] for d in body["documents"]]


@pytest.mark.parametrize("limit", [1, 2])
def test_a_batch_runs_at_most_max_concurrency_documents(settings, upstage, limit):
    settings.max_concurrency = limit
    lock, active, peak = threading.Lock(), [0], [0]
    # Each OCR call waits until `limit` calls are in flight, so the peak must reach the limit.
    together = threading.Barrier(limit)

    def ocr(_request) -> httpx.Response:
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        together.wait(timeout=10)
        with lock:
            active[0] -= 1
        return recorded("ocr_consistent")

    upstage.routes["ocr"].mock(side_effect=ocr)
    with TestClient(create_app(settings)) as client:
        batch, _ = upload(client, 4)
        counts = client.get(f"/api/batches/{batch}").json()["status_counts"]
    assert counts == {S.AUTO_APPROVED: 4}
    assert peak[0] == limit


def test_two_uploads_share_the_limit(settings, upstage):
    settings.max_concurrency = 2
    lock, active, peak = threading.Lock(), [0], [0]

    def slow(response: str):
        def handler(_request) -> httpx.Response:
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.05)
            with lock:
                active[0] -= 1
            return recorded(response)

        return handler

    upstage.routes["classify"].mock(side_effect=slow("classify_bank_statement"))
    upstage.routes["ocr"].mock(side_effect=slow("ocr_consistent"))
    upstage.routes["extract"].mock(side_effect=slow("extract_consistent"))
    app = create_app(settings)
    start, results = threading.Barrier(2), []

    def one_upload(prefix: str) -> None:
        start.wait(timeout=10)
        results.append(upload(client, 3, prefix)[0])

    with TestClient(app) as client:  # started once: two starts would both create the tables
        threads = [threading.Thread(target=one_upload, args=(p,)) for p in ("a", "b")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(results) == 2
        for batch in results:
            counts = client.get(f"/api/batches/{batch}").json()["status_counts"]
            assert counts == {S.AUTO_APPROVED: 3}
    assert peak[0] == 2


def test_a_review_decision_waits_for_a_free_slot(settings, upstage):
    settings.max_concurrency = 1
    upstage.routes["classify"].mock(return_value=classify_says("bank_statement", 0.5))
    app = create_app(settings)
    pipeline = app.state.pipeline
    with TestClient(app) as client:
        _, [doc_id] = upload(client, 1)
        task = client.get(f"/api/documents/{doc_id}").json()["pending_review_task_id"]
        with app.state.session_factory() as session:
            pipeline.resolve_classification(session, task, "bank_statement")
        with pipeline._slots:  # another document is running
            worker = threading.Thread(target=pipeline.start_extraction, args=(doc_id,))
            worker.start()
            worker.join(timeout=0.3)
            assert worker.is_alive()
            assert upstage.routes["ocr"].call_count == 0
        worker.join(timeout=10)
        assert client.get(f"/api/documents/{doc_id}").json()["status"] == S.AUTO_APPROVED


def test_rate_limiter_is_shared_by_all_threads():
    slept: list[float] = []
    limiter = RateLimiter(1, sleep=slept.append, clock=lambda: 100.0)  # the clock stands still
    threads = [threading.Thread(target=limiter.wait) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(slept) == [1.0, 2.0, 3.0, 4.0]  # one goes at once, the rest one second apart


def test_default_limits_match_the_api():
    settings = Settings(_env_file=None, database_url="sqlite:///:memory:")
    pipeline = create_app(settings).state.pipeline
    assert pipeline.max_concurrency == 4
    assert pipeline.classifier.limiter.interval == pytest.approx(1 / 1.5)  # 90 per minute
    assert pipeline.ocr_reader.limiter.interval == pytest.approx(1 / 3)  # 3 requests per second
    assert pipeline.extractor.limiter.interval == pytest.approx(1 / 0.8)  # the API allows 1 per second


def test_one_failed_document_does_not_stop_the_batch(client, upstage):
    lock, seen = threading.Lock(), [0]

    def extract(_request) -> httpx.Response:
        with lock:
            seen[0] += 1
            first = seen[0] == 1
        return httpx.Response(400) if first else recorded("extract_consistent")

    upstage.routes["extract"].mock(side_effect=extract)
    batch, _ = upload(client, 4)
    counts = client.get(f"/api/batches/{batch}").json()["status_counts"]
    assert counts == {S.FAILED: 1, S.AUTO_APPROVED: 3}


def test_rate_limit_errors_fail_the_document_after_all_attempts(client, upstage):
    upstage.routes["extract"].mock(return_value=httpx.Response(429))
    _, [doc_id] = upload(client, 1)
    doc = client.get(f"/api/documents/{doc_id}").json()
    assert (doc["status"], doc["error_code"]) == (S.FAILED, "extract_http_429")
    assert upstage.routes["extract"].call_count == 3


def test_simultaneous_retries_extract_once(client, upstage):
    upstage.routes["extract"].mock(return_value=httpx.Response(400))
    _, [doc_id] = upload(client, 1)
    upstage.routes["extract"].mock(return_value=recorded("extract_consistent"))
    before = upstage.routes["extract"].call_count
    barrier, codes = threading.Barrier(3), []

    # One running app: leaving a second TestClient would close the shared HTTP client.
    def retry() -> None:
        barrier.wait()
        codes.append(client.post(f"/api/documents/{doc_id}/retry").status_code)

    threads = [threading.Thread(target=retry) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [202, 409, 409]
    assert upstage.routes["extract"].call_count == before + 1


def test_extracting_a_document_again_replaces_its_fields(app, client):
    _, [doc_id] = upload(client, 1)
    with app.state.session_factory() as session:
        session.get(Document, doc_id).status = S.EXTRACTING
        session.commit()
    app.state.pipeline.start_extraction(doc_id)
    with app.state.session_factory() as session:
        assert len(extracted_fields_repo.list_for_document(session, doc_id)) == 5 + 15 * 6


@pytest.mark.parametrize(("tau", "status"), [(0.0, S.AUTO_APPROVED), (1.0, S.EXTRACTION_REVIEW)])
def test_tau_ocr_setting_reaches_the_gate(settings, tau, status):
    settings.tau_ocr = tau
    with TestClient(create_app(settings)) as client:
        _, [doc_id] = upload(client, 1)
        assert client.get(f"/api/documents/{doc_id}").json()["status"] == status


def test_mixed_batch_extracts_only_bank_statements(settings, upstage):
    settings.max_concurrency = 1  # classify answers in upload order
    upstage.routes["classify"].mock(side_effect=[
        classify_says("invoice"), recorded("classify_bank_statement"),
        classify_says("bank_statement", 0.5),
    ])
    with TestClient(create_app(settings)) as client:
        batch, _ = upload(client, 3)
        counts = client.get(f"/api/batches/{batch}").json()["status_counts"]
    assert counts == {S.DONE_UNSUPPORTED: 1, S.AUTO_APPROVED: 1, S.CLASSIFICATION_REVIEW: 1}
    assert upstage.routes["extract"].call_count == 1
