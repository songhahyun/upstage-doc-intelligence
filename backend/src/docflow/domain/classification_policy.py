"""Route a classification result: extract, unsupported, or human review.

Feature: F2 (see docs/design.md)

- No text detected, `others`, or a label outside the declared classes → review, whatever
  the confidence (`others` comes back at 0.95 for unrelated documents, docs/api-notes.md §1).
- Confidence below `tau_cls`, or missing → review. Confidence equal to `tau_cls` passes.
- Otherwise the model label is final: `bank_statement` → extract, anything else → unsupported.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from docflow.clients.upstage_classify import ClassificationResult
from docflow.domain.enums import OTHERS_LABEL, DocumentLabel, ReviewReason

KNOWN_LABELS = frozenset(label.value for label in DocumentLabel)


class RouteAction(StrEnum):
    EXTRACT = "extract"
    UNSUPPORTED = "unsupported"
    REVIEW = "review"


@dataclass(frozen=True)
class Route:
    action: RouteAction
    reasons: tuple[ReviewReason, ...] = ()


def route(result: ClassificationResult, tau_cls: float) -> Route:
    if result.no_text:
        return Route(RouteAction.REVIEW, (ReviewReason.NO_TEXT,))

    reasons: list[ReviewReason] = []
    if result.label == OTHERS_LABEL:
        reasons.append(ReviewReason.OTHERS)
    elif result.label not in KNOWN_LABELS:
        reasons.append(ReviewReason.UNKNOWN_LABEL)
    if result.confidence is None:
        reasons.append(ReviewReason.MISSING_CONFIDENCE)
    elif result.confidence < tau_cls:
        reasons.append(ReviewReason.LOW_CONFIDENCE)

    if reasons:
        return Route(RouteAction.REVIEW, tuple(reasons))
    return Route(final_action(result.label))


def final_action(label: str | None) -> RouteAction:
    """Where a final label (from the model or a reviewer) sends the document."""
    if label == DocumentLabel.BANK_STATEMENT:
        return RouteAction.EXTRACT
    return RouteAction.UNSUPPORTED
