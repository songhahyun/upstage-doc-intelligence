from docflow.privacy.masking import mask_account_number, mask_name


def test_mask_hangul_names():
    assert mask_name("홍길동") == "홍*동"
    assert mask_name("이몽") == "이*"


def test_mask_latin_name():
    assert mask_name("John Smith") == "J*** S****"


def test_mask_account_number_keeps_last_four_and_separators():
    assert mask_account_number("123-456-789012") == "***-***-**9012"
    assert mask_account_number("GB29NWBK60161331926819") == "*" * 18 + "6819"
