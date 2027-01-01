"""F3 OCR and Information Extract clients: requests, parsing, errors, rate limit (mocked HTTP)."""
from __future__ import annotations

import json

import httpx
import pytest

from docflow.clients.base import CallAttempt, RateLimiter, UpstageHttp
from docflow.clients.upstage_extract import ExtractError, UpstageExtractClient
from docflow.clients.upstage_ocr import UpstageOcrClient
from tests.conftest import UPSTAGE, png, recorded

IMAGE = png("statement")


SHARED = httpx.Client()  # building one loads the TLS certificates, which is slow


def http(api_key: str = "test-key") -> UpstageHttp:
    return UpstageHttp(api_key, UPSTAGE, client=SHARED, max_attempts=3, sleep=lambda _s: None)


def call(kind: str, *, api_key: str = "test-key", limiter: RateLimiter | None = None):
    attempts: list[CallAttempt] = []
    if kind == "ocr":
        client = UpstageOcrClient(http(api_key), limiter=limiter)
        return client.ocr(IMAGE, on_attempt=attempts.append), attempts
    client = UpstageExtractClient(http(api_key), limiter=limiter)
    return client.extract(IMAGE, on_attempt=attempts.append), attempts


def ie_response(content: object, arguments: object = None) -> httpx.Response:
    message: dict = {"content": content if isinstance(content, str) else json.dumps(content)}
    if arguments is not None:
        message["tool_calls"] = [{"function": {"arguments": arguments}}]
    return httpx.Response(200, json={"choices": [{"message": message}]})


def test_extract_request(upstage):
    call("extract")
    request = upstage.routes["extract"].calls.last.request
    assert request.headers["Authorization"] == "Bearer test-key"
    body = json.loads(request.content)
    assert (body["model"], body["mode"]) == ("information-extract", "standard")
    assert (body["location"], body["location_granularity"], body["confidence"]) == (True, "word", True)
    schema = body["response_format"]["json_schema"]["schema"]["properties"]
    assert set(schema) == {
        "owner_name", "account_number", "bank_name", "balance", "opening_balance", "deposit_amount",
        "transactions",
    }
    assert set(schema["transactions"]["items"]["properties"]) == {
        "row_type", "date", "description", "debit", "credit", "balance",
    }


def test_extract_parses_a_recorded_response(upstage):
    result, [attempt] = call("extract")
    assert result.fields["balance"] == "€ 3,100,000,000.00"
    assert result.fields["bank_name"] == ""
    assert [r["row_type"] for r in result.rows] == ["opening"] + ["transaction"] * 13 + ["closing"]
    assert result.confidences["owner_name"] == "high"
    location = result.locations["transactions[1].credit"]
    assert location.page == 1 and len(location.boxes) == 1
    assert all(0 <= n <= 1 for n in location.boxes[0])
    assert result.locations["transactions[1].debit"].boxes == ()  # blank cell
    assert (attempt.mode, attempt.pages_billed, attempt.http_status) == ("standard", 1, 200)
    assert attempt.input_tokens and attempt.output_tokens


def test_extract_tolerates_missing_optional_values(upstage):
    upstage.routes["extract"].mock(
        return_value=ie_response({"owner_name": None, "transactions": [{"credit": 5}]}, {})
    )
    result, _ = call("extract")
    assert set(result.fields.values()) == {""}
    assert result.rows == [
        {"row_type": "transaction", "date": "", "description": "", "debit": "", "credit": "5",
         "balance": ""}
    ]


def test_extract_without_evidence_keeps_the_values(upstage):
    upstage.routes["extract"].mock(return_value=ie_response({"owner_name": "Jane Doe"}))
    result, _ = call("extract")
    assert result.fields["owner_name"] == "Jane Doe"
    assert (result.locations, result.confidences) == ({}, {})


def test_filled_in_date_and_row_type_have_no_model_confidence(upstage):
    leaf = {"_value": "", "confidence": "low", "page": -1, "word_coordinates": []}
    rows = [{"date": "2 Jan", "debit": "1"}, {"date": "", "debit": "2"}]
    args = {"transactions": [{}, {"date": leaf, "row_type": leaf, "credit": leaf}]}
    upstage.routes["extract"].mock(
        return_value=ie_response({"transactions": rows}, json.dumps(args))
    )
    result, _ = call("extract")
    assert (result.rows[1]["date"], result.rows[1]["date_carried"]) == ("2 Jan", True)
    assert result.confidences == {"transactions[1].credit": "low"}


def test_overruled_row_type_has_no_model_confidence(upstage):
    leaf = {"_value": "", "confidence": "low", "page": -1, "word_coordinates": []}
    rows = [{"row_type": "closing", "debit": "1"}, {"row_type": "closing", "balance": "2"}]
    args = {"transactions": [{"row_type": leaf}, {"row_type": leaf}]}
    upstage.routes["extract"].mock(
        return_value=ie_response({"transactions": rows}, json.dumps(args))
    )
    result, _ = call("extract")
    assert [r["row_type"] for r in result.rows] == ["transaction", "closing"]
    assert result.confidences == {"transactions[1].row_type": "low"}


def test_repr_hides_personal_data(upstage):
    result, _ = call("extract")
    ocr, _ = call("ocr")
    assert result.fields["owner_name"] not in repr(result) + repr(ocr) + repr(list(result.values()))


def test_ocr_request_and_parsing(upstage):
    result, [attempt] = call("ocr")
    request = upstage.routes["ocr"].calls.last.request
    assert request.headers["Content-Type"].startswith("multipart/form-data")
    assert b'name="model"\r\n\r\nocr' in request.content
    assert b'filename="document.png"' in request.content and IMAGE in request.content
    [words] = result.pages
    assert len(words) == 151
    assert all(0 <= n <= 1 for w in words for n in w.box)
    assert (attempt.endpoint, attempt.pages_billed, attempt.mode) == ("document-ocr", 1, None)


@pytest.mark.parametrize(
    ("kind", "response", "code"),
    [
        ("ocr", httpx.Response(400), "ocr_http_400"),
        ("ocr", httpx.Response(200, text="<html>"), "ocr_bad_response"),
        ("ocr", httpx.Response(200, json={"pages": None}), "ocr_bad_response"),
        ("ocr", httpx.Response(200, json={"pages": [7]}), "ocr_bad_response"),
        ("extract", httpx.Response(401), "extract_http_401"),
        ("extract", httpx.Response(200, text="<html>"), "extract_bad_response"),
        ("extract", httpx.Response(200, json={"choices": []}), "extract_bad_response"),
        ("extract", ie_response('{"owner_name": "cut o'), "extract_bad_response"),
        ("extract", ie_response({"transactions": ["row"]}), "extract_bad_response"),
        ("extract", ie_response([]), "extract_bad_response"),
    ],
)
def test_errors_get_a_code(upstage, kind, response, code):
    upstage.routes[kind].mock(return_value=response)
    with pytest.raises(ExtractError) as caught:
        call(kind)
    assert caught.value.code == code
    assert upstage.routes[kind].call_count == 1  # not retried


@pytest.mark.parametrize("kind", ["ocr", "extract"])
def test_transient_errors_are_retried(upstage, kind):
    upstage.routes[kind].mock(
        side_effect=[httpx.Response(429), httpx.ReadTimeout("slow"), recorded(f"{kind}_consistent")]
    )
    _, attempts = call(kind)
    assert [(a.attempt, a.status, a.error) for a in attempts] == [
        (1, "error", "http_429"), (2, "error", "timeout"), (3, "success", None),
    ]


@pytest.mark.parametrize("kind", ["ocr", "extract"])
def test_timeout_and_missing_key(upstage, kind):
    upstage.routes[kind].mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(ExtractError) as caught:
        call(kind)
    assert caught.value.code == f"{kind}_timeout"
    calls = upstage.routes[kind].call_count
    with pytest.raises(ExtractError) as caught:
        call(kind, api_key="")
    assert caught.value.code == "missing_api_key"
    assert upstage.routes[kind].call_count == calls


def test_rate_limiter_spaces_calls_and_applies_to_retries(upstage):
    now, slept = [100.0], []

    def sleep(seconds: float) -> None:
        slept.append(round(seconds, 3))
        now[0] += seconds

    limiter = RateLimiter(2, sleep=sleep, clock=lambda: now[0])
    upstage.routes["extract"].mock(
        side_effect=[httpx.Response(503), recorded("extract_consistent")]
    )
    call("extract", limiter=limiter)
    assert slept == [0.5]  # first attempt at once, the retry half a second later
    now[0] += 10
    limiter.wait()
    assert slept == [0.5]

    off = RateLimiter(0, sleep=sleep, clock=lambda: now[0])
    off.wait()
    off.wait()
    assert slept == [0.5]


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"Requests": "1007"}, 7.0),
        ({"Requests": "1003", "Pages": "1020"}, 20.0),  # every limit must have recovered
        ({"Requests": "1000"}, 0.5),  # already due: the usual backoff
        ({"Requests": "soon"}, 0.5),
        ({}, 0.5),
        ({"Requests": "9000"}, 60.0),  # capped
    ],
)
def test_429_waits_as_long_as_the_api_says(upstage, headers, expected):
    headers = {f"X-Upstage-RateLimit-Retry-After-{k}": v for k, v in headers.items()}
    upstage.routes["extract"].mock(
        side_effect=[httpx.Response(429, headers=headers), recorded("extract_consistent")]
    )
    waits: list[float] = []
    client = UpstageHttp(
        "k", UPSTAGE, client=SHARED, backoff_seconds=0.5, sleep=waits.append, now=lambda: 1000.0
    )
    UpstageExtractClient(client).extract(IMAGE, on_attempt=lambda _a: None)
    assert waits == [expected]


def test_429_also_holds_back_other_calls(upstage):
    upstage.routes["extract"].mock(
        side_effect=[
            httpx.Response(429, headers={"X-Upstage-RateLimit-Retry-After-Requests": "1007"}),
            recorded("extract_consistent"),
        ]
    )
    held: list[float] = []
    limiter = RateLimiter(1, sleep=held.append, clock=lambda: 100.0)  # the clock stands still
    client = UpstageHttp("k", UPSTAGE, client=SHARED, sleep=lambda _s: None, now=lambda: 1000.0)
    UpstageExtractClient(client, limiter=limiter).extract(IMAGE, on_attempt=lambda _a: None)
    limiter.wait()  # another document's call
    assert held == [7.0, 8.0]
