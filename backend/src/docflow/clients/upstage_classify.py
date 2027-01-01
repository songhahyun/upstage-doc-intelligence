"""Upstage Document Classify client.

Feature: F2 (see docs/design.md, docs/api-notes.md §1)

OpenAI-compatible chat completions: the image goes in `messages` as a base64 data URL and
the classes are declared in `response_format` as a JSON schema. The label is
`choices[0].message.content`; the 0–1 confidence is `confidence_score` inside
`tool_calls[0].function.arguments` (an object for Classify, a string for IE; both accepted).
An image with no text is rejected with HTTP 400; that is an outcome (`no_text`), not a
failed call.
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any

import httpx

from docflow.clients.base import OnAttempt, RateLimiter, UpstageCallError, UpstageHttp
from docflow.domain.enums import OTHERS_LABEL, DocumentLabel

PATH = "/v1/document-classification/chat/completions"
MODEL = "document-classify"
ENDPOINT = "document-classify"
NO_TEXT_MARKER = "No text elements were detected"

# Each description is a natural-language hint to the model, so wording matters.
# Same wording as the M0 probe (scripts/probe_classify.py).
CLASSES: list[tuple[str, str]] = [
    (DocumentLabel.INVOICE, "Commercial invoice requesting payment, with itemized charges and billing details"),
    (DocumentLabel.RECEIPT, "Proof of payment from a store or service, usually with items and a paid total"),
    (DocumentLabel.PASSPORT, "Passport identity page with photo, personal details and a machine-readable zone"),
    (DocumentLabel.BANK_STATEMENT, "Bank account statement listing transactions and balances for a period"),
    (OTHERS_LABEL, "Any document or image that is none of the above"),
]


@dataclass(frozen=True)
class ClassificationResult:
    label: str | None  # None when no_text
    confidence: float | None  # None when absent or not a number in [0, 1]
    no_text: bool = False
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


class ClassifyError(Exception):
    """Classification failed; `code` becomes the document's error_code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def request_body(image: bytes) -> dict[str, Any]:
    url = "data:application/octet-stream;base64," + base64.b64encode(image).decode("ascii")
    schema = {"type": "string", "oneOf": [{"const": c, "description": d} for c, d in CLASSES]}
    return {
        "model": MODEL,
        "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}]}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "document-classify", "schema": schema},
        },
    }


def is_no_text(resp: httpx.Response) -> bool:
    if resp.status_code != 400:
        return False
    try:
        message = resp.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return False
    return isinstance(message, str) and NO_TEXT_MARKER in message


def parse_response(body: dict[str, Any]) -> ClassificationResult:
    try:
        message = body["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ClassifyError("classify_bad_response", "Response has no choices[0].message.") from exc
    label = _parse_label(message.get("content"))
    if label is None:
        raise ClassifyError("classify_bad_response", "Response has no label.")
    return ClassificationResult(label=label, confidence=_parse_confidence(message), raw=body)


def _parse_label(content: Any) -> str | None:
    if not isinstance(content, str):
        return None
    label = content.strip()
    if label.startswith('"'):  # tolerate a JSON-encoded string
        try:
            label = json.loads(label)
        except ValueError:
            return None
    return label.strip() or None if isinstance(label, str) else None


def _parse_confidence(message: dict[str, Any]) -> float | None:
    try:
        args = message["tool_calls"][0]["function"]["arguments"]
    except (KeyError, IndexError, TypeError):
        return None
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return None
    if not isinstance(args, dict):
        return None
    # Expected under "document_type"; accept the first object carrying a confidence_score.
    candidates = [args.get("document_type"), *args.values()]
    for value in candidates:
        if isinstance(value, dict) and "confidence_score" in value:
            score = value["confidence_score"]
            if isinstance(score, bool) or not isinstance(score, int | float):
                return None
            return float(score) if 0.0 <= score <= 1.0 else None
    return None


class UpstageClassifyClient:
    def __init__(self, http: UpstageHttp, *, limiter: RateLimiter | None = None) -> None:
        self.http = http
        self.limiter = limiter

    def classify(self, image: bytes, *, on_attempt: OnAttempt) -> ClassificationResult:
        try:
            resp = self.http.post_json(
                PATH,
                request_body(image),
                endpoint=ENDPOINT,
                on_attempt=on_attempt,
                is_ok=lambda r: r.is_success or is_no_text(r),
                pages_billed=1,  # single-page images only (design §7)
                limiter=self.limiter,
            )
        except UpstageCallError as exc:
            code = exc.code if exc.code == "missing_api_key" else f"classify_{exc.code}"
            raise ClassifyError(code, str(exc)) from exc

        if is_no_text(resp):
            return ClassificationResult(label=None, confidence=None, no_text=True, raw=resp.json())
        if not resp.is_success:
            raise ClassifyError(
                f"classify_http_{resp.status_code}",
                f"Classify returned HTTP {resp.status_code}: {resp.text[:300]}",
            )
        try:
            body = resp.json()
        except ValueError as exc:
            raise ClassifyError("classify_bad_response", "Response is not JSON.") from exc
        return parse_response(body)
