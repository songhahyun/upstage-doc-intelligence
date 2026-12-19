import pytest

from docflow.domain.confidence import low_ie_confidence_needs_review


@pytest.mark.parametrize(
    ("path", "value", "expected"),
    [
        ("bank_name", "", False),  # optional and not printed: nothing to review
        ("bank_name", None, False),
        ("bank_name", "HSBC", True),
        ("deposit_amount", "€90,000,000", True),
        ("balance", "", True),  # required: an empty value is reviewed anyway
        ("owner_name", "  ", True),
        ("transactions[3].credit", "", False),
        ("transactions[3].credit", "82,000,000", True),
    ],
)
def test_low_ie_confidence_needs_review(path, value, expected):
    assert low_ie_confidence_needs_review(path, value) is expected
