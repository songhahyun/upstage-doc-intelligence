"""F1 file-level duplicate detection and batch upload (milestone M1)."""
from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

from docflow.pipeline.intake import IncomingFile, clean_filename, ingest_files
from docflow.pipeline.states import DocumentStatus as S
from docflow.storage.models import ApiCall, Batch, Document
from tests.conftest import jpeg, png


def new_batch(client, name: str | None = None) -> str:
    res = client.post("/api/batches", json={"name": name} if name else None)
    assert res.status_code == 201, res.text
    return res.json()["id"]


def upload(client, batch_id: str, *files: tuple[str, bytes]):
    return client.post(
        f"/api/batches/{batch_id}/documents",
        files=[("files", (name, data, "application/octet-stream")) for name, data in files],
    )


def db(app):
    return app.state.session_factory()


# --- batches ---------------------------------------------------------------


def test_create_batch_with_and_without_name(client):
    res = client.post("/api/batches", json={"name": "December"})
    assert res.status_code == 201
    assert res.json()["id"].startswith("b_")
    assert res.json()["name"] == "December"

    res = client.post("/api/batches")
    assert res.status_code == 201
    assert res.json()["name"] is None


def test_unknown_batch_is_404(client):
    assert client.get("/api/batches/b_missing").status_code == 404
    assert upload(client, "b_missing", ("a.png", png("a"))).status_code == 404


# --- new files -------------------------------------------------------------


def test_new_file_is_stored_and_waits_for_the_pipeline(client):
    batch = new_batch(client)
    res = upload(client, batch, ("stmt_a.png", png("a")), ("photo.JPG", jpeg("b")))
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["batch_id"] == batch
    assert [d["filename"] for d in body["documents"]] == ["stmt_a.png", "photo.JPG"]
    assert all(d["status"] == S.UPLOADED for d in body["documents"])
    assert all(d["duplicate"] is None for d in body["documents"])

    doc_id = body["documents"][0]["id"]
    image = client.get(f"/api/documents/{doc_id}/image")
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content == png("a")

    jpg_id = body["documents"][1]["id"]
    assert client.get(f"/api/documents/{jpg_id}/image").headers["content-type"] == "image/jpeg"


def test_filename_keeps_only_the_base_name():
    assert clean_filename("C:\\Users\\x\\scan.png") == "scan.png"
    assert clean_filename("../../etc/scan.png") == "scan.png"
    assert clean_filename("") == "unnamed"


# --- level 1 duplicates ----------------------------------------------------


def test_same_file_in_another_batch_is_a_file_duplicate(client):
    first_batch = new_batch(client)
    original = upload(client, first_batch, ("stmt_a.png", png("a"))).json()["documents"][0]

    second_batch = new_batch(client)
    res = upload(client, second_batch, ("stmt_a_copy.png", png("a")))
    assert res.status_code == 201
    dup = res.json()["documents"][0]
    assert dup["status"] == S.DUPLICATE_FILE
    info = dup["duplicate"]
    assert info["kind"] == "file"
    assert info["matched_document_id"] == original["id"]
    assert info["matched_batch_id"] == first_batch
    assert info["matched_filename"] == "stmt_a.png"
    assert info["overlap"] is None
    assert info["cost_saved_usd"] == 0.0
    assert datetime.fromisoformat(info["matched_at"]).tzinfo is not None

    # The duplicate stores no image and is reported the same way by GET.
    assert client.get(f"/api/documents/{dup['id']}/image").status_code == 404
    detail = client.get(f"/api/documents/{dup['id']}").json()
    assert detail["duplicate"] == info
    assert detail["has_image"] is False


def test_same_file_twice_in_one_request(client):
    batch = new_batch(client)
    docs = upload(client, batch, ("a.png", png("a")), ("a_again.png", png("a"))).json()[
        "documents"
    ]
    assert docs[0]["status"] == S.UPLOADED
    assert docs[1]["status"] == S.DUPLICATE_FILE
    assert docs[1]["duplicate"]["matched_document_id"] == docs[0]["id"]


def test_failed_original_may_be_reprocessed(client, app):
    batch = new_batch(client)
    original_id = upload(client, batch, ("a.png", png("a"))).json()["documents"][0]["id"]
    with db(app) as session:
        session.get(Document, original_id).status = S.FAILED
        session.commit()

    retry = upload(client, batch, ("a.png", png("a"))).json()["documents"][0]
    assert retry["status"] == S.UPLOADED
    assert retry["duplicate"] is None


def test_duplicate_of_a_duplicate_points_at_the_original(client):
    batch = new_batch(client)
    original_id = upload(client, batch, ("a.png", png("a"))).json()["documents"][0]["id"]
    upload(client, batch, ("b.png", png("a")))
    third = upload(client, batch, ("c.png", png("a"))).json()["documents"][0]
    assert third["duplicate"]["matched_document_id"] == original_id


def test_cost_saved_is_the_originals_recorded_cost(client, app):
    batch = new_batch(client)
    original_id = upload(client, batch, ("a.png", png("a"))).json()["documents"][0]["id"]
    with db(app) as session:
        for endpoint, cost in [("classify", 0.001), ("ocr", 0.0015), ("extract", 0.04)]:
            session.add(
                ApiCall(
                    document_id=original_id,
                    batch_id=batch,
                    provider="upstage",
                    endpoint=endpoint,
                    status="success",
                    est_cost_usd=cost,
                )
            )
        session.commit()

    dup = upload(client, batch, ("copy.png", png("a"))).json()["documents"][0]
    assert abs(dup["duplicate"]["cost_saved_usd"] - 0.0425) < 1e-9


def test_file_duplicate_makes_no_external_http_call(client, upstage):
    batch = new_batch(client)
    upload(client, batch, ("a.png", png("a")))  # the original is classified (M2)
    assert upstage.calls.call_count == 1
    upload(client, batch, ("a.png", png("a")))
    upload(client, new_batch(client), ("a_copy.png", png("a")))
    assert upstage.calls.call_count == 1


def test_concurrent_uploads_of_the_same_file_yield_one_original(app, client):
    with db(app) as session:
        batch = Batch()
        session.add(batch)
        session.commit()
        batch_id = batch.id

    barrier = threading.Barrier(4)

    def worker() -> None:
        with db(app) as session:
            b = session.get(Batch, batch_id)
            barrier.wait()
            ingest_files(
                session,
                app.state.blobs,
                b,
                [IncomingFile("same.png", png("same"))],
                max_bytes=1024,
                max_files_per_batch=50,
            )

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    statuses = sorted(d["status"] for d in client.get(f"/api/batches/{batch_id}").json()["documents"])
    assert statuses == [S.DUPLICATE_FILE] * 3 + [S.UPLOADED]


# --- validation ------------------------------------------------------------


def assert_rejected(res, *codes: str) -> None:
    assert res.status_code == 422, res.text
    assert [e["code"] for e in res.json()["errors"]] == list(codes)


def test_rejects_unsupported_extension(client):
    batch = new_batch(client)
    assert_rejected(upload(client, batch, ("doc.pdf", png("a"))), "unsupported_type")


def test_rejects_file_over_size_limit(client):
    batch = new_batch(client)
    assert_rejected(upload(client, batch, ("big.png", png("x" * 2000))), "too_large")


def test_rejects_content_that_is_not_an_image(client):
    batch = new_batch(client)
    assert_rejected(upload(client, batch, ("fake.png", b"hello")), "not_an_image")
    assert_rejected(upload(client, batch, ("empty.png", b"")), "empty")


def test_one_bad_file_rejects_the_whole_request(client, settings):
    batch = new_batch(client)
    res = upload(client, batch, ("ok.png", png("ok")), ("bad.gif", b"GIF89a"))
    assert_rejected(res, "unsupported_type")
    assert client.get(f"/api/batches/{batch}").json()["documents"] == []
    blob_root = settings.blob_dir
    import os

    assert not os.path.exists(blob_root) or not any(os.scandir(blob_root))


def test_batch_file_limit(client):
    batch = new_batch(client)  # limit is 5 in the test settings
    assert upload(client, batch, *[(f"{i}.png", png(str(i))) for i in range(3)]).status_code == 201
    res = upload(client, batch, *[(f"x{i}.png", png(f"x{i}")) for i in range(3)])
    assert res.status_code == 422
    assert "at most 5" in res.json()["message"]


# --- batch status and image TTL --------------------------------------------


def test_batch_detail_counts_statuses(client):
    batch = new_batch(client)
    upload(client, batch, ("a.png", png("a")), ("b.png", png("b")), ("a2.png", png("a")))
    detail = client.get(f"/api/batches/{batch}").json()
    # The two originals were classified as receipts (default mock) after the upload.
    assert detail["status_counts"] == {S.DONE_UNSUPPORTED: 2, S.DUPLICATE_FILE: 1}
    assert len(detail["documents"]) == 3


def test_expired_image_is_not_served(client, app):
    batch = new_batch(client)
    doc_id = upload(client, batch, ("a.png", png("a"))).json()["documents"][0]["id"]
    with db(app) as session:
        session.get(Document, doc_id).blob_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()
    assert client.get(f"/api/documents/{doc_id}/image").status_code == 404
    assert client.get(f"/api/documents/{doc_id}").json()["has_image"] is False
