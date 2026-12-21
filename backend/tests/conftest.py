from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from docflow.config import Settings
from docflow.main import create_app

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff\xe0"


def png(tag: str) -> bytes:
    """Bytes that pass the PNG signature check; `tag` makes the hash unique."""
    return PNG_MAGIC + tag.encode()


def jpeg(tag: str) -> bytes:
    return JPEG_MAGIC + tag.encode()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,  # never read the developer's .env (API key, secrets, tuned thresholds)
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        blob_dir=str(tmp_path / "blobs"),
        upstage_api_key="test-key-never-used",
        max_upload_bytes=1024,
        max_files_per_batch=5,
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as c:  # runs the lifespan, which creates the tables
        yield c
