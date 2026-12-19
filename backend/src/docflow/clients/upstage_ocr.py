"""Upstage Document OCR client (word text, confidence, bounding boxes).

Feature: F3 (see docs/design.md)

Response parsing is done (docs/api-notes.md §3): word boxes are pixel
vertices; dividing by the page width/height gives the same frame as IE
`word_coordinates`.

TODO:
- ocr(image) -> raw body, through the shared client (F8)
"""
from __future__ import annotations

from docflow.domain.grounding import OcrWord, box_of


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
