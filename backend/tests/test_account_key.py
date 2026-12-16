import pytest

from docflow.privacy.account_key import compute_account_key, normalize_account_number


def test_normalization_ignores_formatting():
    assert normalize_account_number(" 123-456 789.012 ") == "123456789012"
    a = compute_account_key("123-456-789012", secret="s")
    b = compute_account_key("123456789012", secret="s")
    assert a == b


def test_secret_changes_key():
    assert compute_account_key("123", secret="s1") != compute_account_key("123", secret="s2")


def test_bank_name_only_used_when_enabled():
    base = compute_account_key("123", secret="s", bank_name="Bank A")
    assert base == compute_account_key("123", secret="s", bank_name="Bank B")
    assert compute_account_key(
        "123", secret="s", bank_name="Bank A", include_bank=True
    ) != compute_account_key("123", secret="s", bank_name="Bank B", include_bank=True)


def test_rejects_empty_input_and_missing_secret():
    with pytest.raises(ValueError):
        compute_account_key("  - ", secret="s")
    with pytest.raises(ValueError):
        compute_account_key("123", secret="")
