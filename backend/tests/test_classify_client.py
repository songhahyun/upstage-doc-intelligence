"""F2 Upstage Classify client: request shape, response parsing, retries (mocked HTTP)."""
from __future__ import annotations

import base64
import json

import httpx
import pytest

from docflow.clients.base import CallAttempt, UpstageHttp
from docflow.clients.upstage_classify import ClassifyError, UpstageClassifyClient
from tests.conftest import CLASSIFY_URL, UPSTAGE, classify_says, recorded

IMAGE = b"\x89PNG\r\n\x1a\nimage-bytes"


def make_client(api_key: str = "test-key", max_attempts: int = 3) -> UpstageClassifyClient:
    http = UpstageHttp(api_key, UPSTAGE, max_attempts=max_attempts, sleep=lambda _s: None)
    return UpstageClassifyClient(http)


def classify(upstage, response=None, *, side_effect=None, **kwargs):
    route = upstage.routes["classify"]
    if side_effect is not None:
        route.mock(side_effect=side_effect)
    elif response is not None:
        route.mock(return_value=response)
    attempts: list[CallAttempt] = []
    result = make_client(**kwargs).classify(IMAGE, on_attempt=attempts.append)
    return result, attempts


def test_request_carries_the_image_and_the_five_classes(upstage):
    classify(upstage, recorded("classify_bank_statement"))
    request = upstage.routes["classify"].calls.last.request
    assert str(request.url) == CLASSIFY_URL
    assert request.headers["Authorization"] == "Bearer test-key"
    body = json.loads(request.content)
    assert body["model"] == "document-classify"
    url = body["messages"][0]["content"][0]["image_url"]["url"]
    assert url == "data:application/octet-stream;base64," + base64.b64encode(IMAGE).decode()
    schema = body["response_format"]["json_schema"]["schema"]
    assert [c["const"] for c in schema["oneOf"]] == [
        "invoice",
        "receipt",
        "passport",
        "bank_statement",
        "others",
    ]
    assert all(c["description"] for c in schema["oneOf"])


def test_parses_a_recorded_response(upstage):
    result, attempts = classify(upstage, recorded("classify_bank_statement"))
    assert result.label == "bank_statement"
    assert result.confidence == 0.99
    assert result.no_text is False
    [attempt] = attempts
    assert attempt.status == "success"
    assert attempt.http_status == 200
    assert attempt.endpoint == "document-classify"
    assert attempt.pages_billed == 1
    assert attempt.input_tokens == 1852
    assert attempt.output_tokens == 61


def test_arguments_given_as_a_json_string_are_parsed(upstage):
    result, _ = classify(upstage, classify_says("invoice", 0.93, arguments_as_string=True))
    assert (result.label, result.confidence) == ("invoice", 0.93)


@pytest.mark.parametrize("bad", [None, "high", 1.5, -0.1, True])
def test_unusable_confidence_becomes_none(upstage, bad):
    result, _ = classify(upstage, classify_says("receipt", bad))
    assert result.label == "receipt"
    assert result.confidence is None


def test_missing_tool_calls_gives_no_confidence(upstage):
    body = {"choices": [{"message": {"content": "receipt"}}]}
    result, _ = classify(upstage, httpx.Response(200, json=body))
    assert (result.label, result.confidence) == ("receipt", None)


def test_no_text_image_is_an_outcome_not_a_failure(upstage):
    result, attempts = classify(upstage, recorded("classify_no_text"))
    assert result.no_text is True
    assert result.label is None
    [attempt] = attempts  # 4xx is not retried
    assert attempt.status == "success"
    assert attempt.http_status == 400
    assert attempt.pages_billed is None


def test_other_client_errors_fail_without_retry(upstage):
    error = httpx.Response(401, json={"error": {"message": "invalid api key"}})
    with pytest.raises(ClassifyError) as exc:
        classify(upstage, error)
    assert exc.value.code == "classify_http_401"
    assert upstage.routes["classify"].call_count == 1


def test_server_error_is_retried_then_succeeds(upstage):
    result, attempts = classify(
        upstage,
        side_effect=[httpx.Response(503), recorded("classify_bank_statement")],
    )
    assert result.label == "bank_statement"
    assert [(a.attempt, a.status, a.http_status) for a in attempts] == [
        (1, "error", 503),
        (2, "success", 200),
    ]


def test_server_error_on_every_attempt_fails(upstage):
    with pytest.raises(ClassifyError) as exc:
        classify(upstage, httpx.Response(500))
    assert exc.value.code == "classify_http_500"
    assert upstage.routes["classify"].call_count == 3


def test_timeouts_are_retried_then_fail(upstage):
    attempts: list[CallAttempt] = []
    upstage.routes["classify"].mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(ClassifyError) as exc:
        make_client().classify(IMAGE, on_attempt=attempts.append)
    assert exc.value.code == "classify_timeout"
    assert [(a.attempt, a.error) for a in attempts] == [(1, "timeout"), (2, "timeout"), (3, "timeout")]


def test_backoff_doubles_between_attempts(upstage):
    upstage.routes["classify"].mock(return_value=httpx.Response(429))
    waits: list[float] = []
    http = UpstageHttp("k", UPSTAGE, max_attempts=3, backoff_seconds=0.5, sleep=waits.append)
    with pytest.raises(ClassifyError):
        UpstageClassifyClient(http).classify(IMAGE, on_attempt=lambda _a: None)
    assert waits == [0.5, 1.0]


def test_missing_api_key_makes_no_call(upstage):
    with pytest.raises(ClassifyError) as exc:
        classify(upstage, api_key="")
    assert exc.value.code == "missing_api_key"
    assert upstage.routes["classify"].call_count == 0


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"content": ""}}]}),
        httpx.Response(200, text="not json"),
    ],
)
def test_malformed_success_response_fails(upstage, response):
    with pytest.raises(ClassifyError) as exc:
        classify(upstage, response)
    assert exc.value.code == "classify_bad_response"
