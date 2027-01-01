from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from docflow.config import Settings
from docflow.main import create_app

FIXTURES = Path(__file__).parent / "fixtures"
UPSTAGE = "https://api.upstage.ai"
CLASSIFY_URL = f"{UPSTAGE}/v1/document-classification/chat/completions"
OCR_URL = f"{UPSTAGE}/v1/document-digitization"
EXTRACT_URL = f"{UPSTAGE}/v1/information-extraction/chat/completions"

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
        upstage_base_url=UPSTAGE,
        upstage_retry_backoff_seconds=0.0,
        upstage_classify_rps=0,  # no rate limits, so tests do not sleep
        upstage_ocr_rps=0,
        upstage_extract_rps=0,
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


# --- Upstage mocks -------------------------------------------------------------
# Tests never call a real API: every outgoing HTTP request must match a mocked route,
# otherwise respx raises. Classify answers `receipt` (0.99) unless a test overrides it;
# OCR and Information Extract answer with the recorded, anonymized consistent statement.


def recorded(name: str) -> httpx.Response:
    """A recorded Upstage response from tests/fixtures/upstage/<name>.json."""
    data = json.loads((FIXTURES / "upstage" / f"{name}.json").read_text(encoding="utf-8"))
    return httpx.Response(data["_status"], json=data["body"])


def classify_body(
    label: Any, confidence: Any = 0.99, *, arguments_as_string: bool = False
) -> dict[str, Any]:
    """A Classify response with the recorded shape, for any label and confidence."""
    arguments: Any = {"document_type": {"_value": label, "confidence_score": confidence}}
    if arguments_as_string:
        arguments = json.dumps(arguments)
    return {
        "model": "document-classify-261113",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": label,
                    "tool_calls": [
                        {
                            "type": "function",
                            "function": {"name": "additional_values", "arguments": arguments},
                        }
                    ],
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 60, "total_tokens": 1060},
    }


def classify_says(label: Any, confidence: Any = 0.99, **kwargs: Any) -> httpx.Response:
    return httpx.Response(200, json=classify_body(label, confidence, **kwargs))


@pytest.fixture(autouse=True)
def upstage() -> Iterator[respx.MockRouter]:
    """Blocks real HTTP. Override Classify with `upstage.routes["classify"].mock(...)`."""
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as router:
        router.post(CLASSIFY_URL, name="classify").mock(return_value=classify_says("receipt"))
        router.post(OCR_URL, name="ocr").mock(return_value=recorded("ocr_consistent"))
        router.post(EXTRACT_URL, name="extract").mock(return_value=recorded("extract_consistent"))
        yield router
