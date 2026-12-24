"""Temporary storage for images (and later raw extraction JSON).

Feature: F1 stores images; TTL cleanup and delete-on-terminal arrive with F7.
Blobs are addressed by a relative key so the database never holds absolute paths.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path


class BlobStore:
    def __init__(self, root: str | Path, ttl_hours: int) -> None:
        self.root = Path(root)
        self.ttl = timedelta(hours=ttl_hours)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root.resolve()):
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
