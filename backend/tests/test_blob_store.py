"""Temporary blob store: keys stay inside the root, also while its folders are being created."""
from __future__ import annotations

import threading

import pytest

from docflow.storage.blob_store import BlobStore


@pytest.mark.parametrize("key", ["../x", "a/../../x", "/x"])
def test_keys_cannot_leave_the_store(tmp_path, key):
    store = BlobStore(tmp_path / "blobs", 24)
    with pytest.raises(ValueError):
        store.put(key, b"x")


def test_first_writes_may_come_at_once(tmp_path):
    """Resolving a path while another thread creates its folder once failed on Windows."""
    errors: list[Exception] = []

    def write(store: BlobStore, name: str, start: threading.Barrier) -> None:
        start.wait()
        try:
            store.put(f"extractions/{name}.json", b"x")
        except Exception as exc:  # noqa: BLE001 - reported by the assertion
            errors.append(exc)

    for attempt in range(150):
        store, start = BlobStore(tmp_path / str(attempt) / "blobs", 24), threading.Barrier(4)
        threads = [threading.Thread(target=write, args=(store, str(i), start)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert errors == []
