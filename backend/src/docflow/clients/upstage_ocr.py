"""Upstage Document OCR client (word text, confidence, bounding boxes).

Feature: F3 (see docs/design.md, docs/api-notes.md §3)

Word boxes are pixel vertices; dividing by the page width and height gives the same
0-1 frame as IE `word_coordinates`.
"""
from __future__ import annotations

from typing import Any

import httpx

from docflow.clients.base import OnAttempt, RateLimiter, UpstageCallError, UpstageHttp
from docflow.clients.upstage_extract import ExtractError
from docflow.domain.extraction import OcrResult
from docflow.domain.grounding import OcrWord, box_of

PATH = "/v1/document-digitization"
MODEL = "ocr"
ENDPOINT = "document-ocr"


def parse_ocr_pages(body: dict) -> list[list[OcrWord]]:
    """Words per page, in page order, with page-normalized boxes."""
    pages: list[list[OcrWord]] = []
    for page in body.get("pages") or []:
        width, height = float(page.get("width") or 0), float(page.get("height") or 0)
        words: list[OcrWord] = []
        for word in page.get("words") or []:
            vertices = (word.get("boundingBox") or {}).get("vertices") or []
            if not vertices or not width or not height:
                continue
            x0, y0, x1, y1 = box_of(vertices)
            words.append(OcrWord(
                text=str(word.get("text") or ""),
                confidence=float(word.get("confidence") or 0.0),
                box=(x0 / width, y0 / height, x1 / width, y1 / height),
            ))
        pages.append(words)
    return pages


def parse_response(body: Any) -> OcrResult:
    if not isinstance(body, dict) or not isinstance(body.get("pages"), list):
        raise ExtractError("ocr_bad_response", "OCR response has no pages.")
    try:
        return OcrResult(pages=parse_ocr_pages(body), raw=body)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ExtractError("ocr_bad_response", "OCR words cannot be read.") from exc


def _pages_billed(resp: httpx.Response) -> int:
    try:
        pages = resp.json().get("numBilledPages")
    except (ValueError, AttributeError):
        pages = None
    return pages if isinstance(pages, int) else 1  # single-page images only (design §7)


class UpstageOcrClient:
    def __init__(self, http: UpstageHttp, *, limiter: RateLimiter | None = None) -> None:
        self.http = http
        self.limiter = limiter

    def ocr(self, image: bytes, *, on_attempt: OnAttempt) -> OcrResult:
        # The user's file name may hold personal data, so a neutral one is sent.
        name = "document.png" if image.startswith(b"\x89PNG") else "document.jpg"
        try:
            resp = self.http.post_file(
                PATH,
                {"model": MODEL},
                {"document": (name, image)},
                endpoint=ENDPOINT,
                on_attempt=on_attempt,
                pages_billed=_pages_billed,
                limiter=self.limiter,
            )
        except UpstageCallError as exc:
            code = exc.code if exc.code == "missing_api_key" else f"ocr_{exc.code}"
            raise ExtractError(code, str(exc)) from exc
        if not resp.is_success:
            raise ExtractError(
                f"ocr_http_{resp.status_code}", f"Document OCR returned HTTP {resp.status_code}."
            )
        try:
            body = resp.json()
        except ValueError as exc:
            raise ExtractError("ocr_bad_response", "Response is not JSON.") from exc
        return parse_response(body)
