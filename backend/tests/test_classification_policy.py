"""F2 routing rules (domain/classification_policy.py)."""
from __future__ import annotations

import pytest

from docflow.clients.upstage_classify import ClassificationResult
from docflow.domain.classification_policy import Route, RouteAction, final_action, route
from docflow.domain.enums import ReviewReason as R

TAU = 0.90


def result(label, confidence=0.99, no_text=False) -> ClassificationResult:
    return ClassificationResult(label=label, confidence=confidence, no_text=no_text)


def test_confident_bank_statement_goes_to_extraction():
    assert route(result("bank_statement"), TAU) == Route(RouteAction.EXTRACT)


@pytest.mark.parametrize("label", ["invoice", "receipt", "passport"])
def test_confident_other_labels_are_unsupported(label):
    assert route(result(label), TAU) == Route(RouteAction.UNSUPPORTED)


def test_confidence_equal_to_tau_passes():
    assert route(result("bank_statement", TAU), TAU).action == RouteAction.EXTRACT


def test_confidence_just_below_tau_goes_to_review():
    assert route(result("bank_statement", 0.8999), TAU) == Route(
        RouteAction.REVIEW, (R.LOW_CONFIDENCE,)
    )


def test_others_goes_to_review_whatever_the_confidence():
    # `others` came back at 0.95 for unrelated documents in the M0 probe.
    assert route(result("others", 1.0), TAU) == Route(RouteAction.REVIEW, (R.OTHERS,))


@pytest.mark.parametrize("label", ["contract", "Bank_Statement", ""])
def test_label_outside_the_declared_classes_goes_to_review(label):
    assert route(result(label, 0.99), TAU) == Route(RouteAction.REVIEW, (R.UNKNOWN_LABEL,))


def test_missing_confidence_goes_to_review():
    assert route(result("receipt", None), TAU) == Route(
        RouteAction.REVIEW, (R.MISSING_CONFIDENCE,)
    )


def test_reasons_accumulate():
    assert route(result("others", 0.3), TAU).reasons == (R.OTHERS, R.LOW_CONFIDENCE)


def test_no_text_goes_to_review():
    assert route(result(None, None, no_text=True), TAU) == Route(RouteAction.REVIEW, (R.NO_TEXT,))


def test_final_action_for_reviewer_labels():
    assert final_action("bank_statement") == RouteAction.EXTRACT
    for label in ["invoice", "receipt", "passport", "others"]:
        assert final_action(label) == RouteAction.UNSUPPORTED
