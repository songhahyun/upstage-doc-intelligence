"""Temporary storage for images and raw extraction JSON.

Feature: F1 stores images, F3 raw OCR and IE responses; TTL cleanup and delete-on-terminal arrive with F7.
Blobs are addressed by a relative key so the database never holds absolute paths.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path


def extraction_key(document_id: str) -> str:
    """Where a document's raw OCR and IE responses are kept, with the image's lifetime."""
    return f"extractions/{document_id}.json"


def confirmed_key(document_id: str) -> str:
    """Where the values a reviewer confirmed are kept until they are persisted (F7)."""
    return f"extractions/{document_id}.confirmed.json"


class BlobStore:
    def __init__(self, root: str | Path, ttl_hours: int) -> None:
        self.root = Path(os.path.abspath(root))
        self.ttl = timedelta(hours=ttl_hours)

    def _path(self, key: str) -> Path:
        # Compared as text: Path.resolve() reads the disk, and on Windows its answer can change
        # form while another thread is creating the folder.
        path = Path(os.path.normpath(self.root / key))
        if not path.is_relative_to(self.root):
            raise ValueError(f"blob key escapes the store: {key!r}")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes | None:
        path = self._path(key)
        return path.read_bytes() if path.is_file() else None

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def expires_at(self, now: datetime) -> datetime:
        return now + self.ttl
