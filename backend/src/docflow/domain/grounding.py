"""Grounding: check an extracted value against the OCR words at its location (F4 rules 2-3).

Information Extract returns, per value, the boxes of the words it read
(`word_coordinates`, page-normalized 0-1). Document OCR reads the same page
independently. The OCR words whose centers fall inside those boxes are the
"evidence" for the value:

- rule 3, grounding: the evidence text must equal the extracted value, compared
  by kind (amount, date, or text with spacing and punctuation ignored);
- rule 2, OCR confidence: the lowest word confidence in the evidence must reach
  tau_ocr.

A value with no location, or a location with no OCR words in it, cannot be
checked and is reviewed. Empty values are not grounded (nothing was read).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from docflow.domain.parsing import amounts_equal, normalize_amount, normalize_date

Box = tuple[float, float, float, float]  # x0, y0, x1, y1, page-normalized


@dataclass(frozen=True)
class OcrWord:
    text: str
    confidence: float
    box: Box


@dataclass(frozen=True)
class Location:
    page: int  # 1-based, as IE reports it
    boxes: tuple[Box, ...]


@dataclass(frozen=True)
class Grounding:
    status: str  # "grounded" | "mismatch" | "no_location" | "no_words"
    evidence: str = ""
    min_confidence: float | None = None

    def reasons(self, tau_ocr: float) -> list[str]:
        out = {
            "mismatch": ["value differs from OCR text"],
            "no_location": ["no location to ground"],
            "no_words": ["no OCR words at location"],
        }.get(self.status, [])
        if self.min_confidence is not None and self.min_confidence < tau_ocr:
            out.append("OCR confidence low")
        return out


def box_of(points: list[dict]) -> Box:
    xs = [float(p["x"]) for p in points]
    ys = [float(p["y"]) for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def words_in(location: Location, page_words: list[OcrWord], pad: float = 0.003) -> list[OcrWord]:
    """OCR words whose centers lie inside any of the location's boxes, in box order."""
    found: list[OcrWord] = []
    for x0, y0, x1, y1 in location.boxes:
        inside = [
            w for w in page_words
            if w not in found
            and x0 - pad <= (w.box[0] + w.box[2]) / 2 <= x1 + pad
            and y0 - pad <= (w.box[1] + w.box[3]) / 2 <= y1 + pad
        ]
        found += sorted(inside, key=lambda w: w.box[0])
    return found


def _compact(value: object) -> str:
    return re.sub(r"[\W_]+", "", str(value)).casefold()


def same_value(kind: str, value: object, evidence: str) -> bool:
    if kind == "amount" and normalize_amount(value) is not None:
        return amounts_equal(value, evidence)
    if kind == "date":
        mine, theirs = normalize_date(value), normalize_date(evidence)
        if mine is not None and theirs is not None:
            return mine == theirs
    return _compact(value) == _compact(evidence)


def ground(kind: str, value: object, location: Location | None,
           pages: list[list[OcrWord]]) -> Grounding:
    if location is None or not location.boxes or not 1 <= location.page <= len(pages):
        return Grounding("no_location")
    words = words_in(location, pages[location.page - 1])
    if not words:
        return Grounding("no_words")
    evidence = " ".join(w.text for w in words)
    low = min(w.confidence for w in words)
    if same_value(kind, value, evidence):
        return Grounding("grounded", evidence, low)
    # IE may point at every place the value is printed (an amount repeated in the
    # description column): grounded when each box holds the whole value.
    per_box = [
        " ".join(w.text for w in words_in(Location(location.page, (box,)), pages[location.page - 1]))
        for box in location.boxes
    ]
    per_box = [text for text in per_box if text]
    if len(per_box) > 1 and all(same_value(kind, value, text) for text in per_box):
        return Grounding("grounded", evidence, low)
    return Grounding("mismatch", evidence, low)
