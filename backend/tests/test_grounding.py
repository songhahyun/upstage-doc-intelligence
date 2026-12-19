from docflow.clients.upstage_extract import parse_locations
from docflow.clients.upstage_ocr import parse_ocr_pages
from docflow.domain.grounding import Location, OcrWord, ground


def word(text, x0, conf=0.99):
    return OcrWord(text, conf, (x0, 0.10, x0 + 0.08, 0.12))


PAGE = [word("Paid", 0.10), word("in", 0.20), word("€90,000,000", 0.30),
        word("Banking", 0.50), word("82,000,000", 0.70, conf=0.60)]


def at(*x0s, page=1):
    return Location(page, tuple((x, 0.10, x + 0.08, 0.12) for x in x0s))


def test_grounded_amount_ignores_currency_and_separators():
    assert ground("amount", "90000000", at(0.30), [PAGE]).status == "grounded"


def test_joined_value_read_from_one_box_is_a_mismatch():
    g = ground("amount", "€90,000,000, €510,201,000, €8,000,000", at(0.30), [PAGE])
    assert g.status == "mismatch"
    assert g.reasons(0.85) == ["value differs from OCR text"]


def test_value_printed_twice_is_grounded():
    page = [word("102,000,000", 0.30), word("102,000,000", 0.70)]
    assert ground("amount", "102,000,000", at(0.30, 0.70), [page]).status == "grounded"


def test_low_ocr_confidence_is_a_reason_even_when_grounded():
    g = ground("amount", "82,000,000", at(0.70), [PAGE])
    assert g.status == "grounded"
    assert g.reasons(0.85) == ["OCR confidence low"]


def test_text_compares_without_spacing_or_punctuation():
    assert ground("text", "paid in", at(0.10, 0.20), [PAGE]).status == "grounded"


def test_no_location_and_no_words():
    assert ground("text", "x", None, [PAGE]).status == "no_location"
    assert ground("text", "x", at(0.30, page=2), [PAGE]).status == "no_location"
    assert ground("text", "x", at(0.90), [PAGE]).status == "no_words"


def test_parse_ocr_pages_normalizes_pixels():
    body = {"pages": [{"width": 200, "height": 100, "words": [{
        "text": "HSBC", "confidence": 0.9,
        "boundingBox": {"vertices": [{"x": 20, "y": 10}, {"x": 60, "y": 10},
                                     {"x": 60, "y": 20}, {"x": 20, "y": 21}]},
    }]}]}
    assert parse_ocr_pages(body) == [[OcrWord("HSBC", 0.9, (0.1, 0.1, 0.3, 0.21))]]


def test_parse_locations_uses_word_boxes_per_path():
    box = [{"x": 0.1, "y": 0.2}, {"x": 0.3, "y": 0.2}, {"x": 0.3, "y": 0.25}, {"x": 0.1, "y": 0.25}]
    args = {
        "balance": {"_value": "", "page": -1, "word_coordinates": []},
        "transactions": [{"credit": {"_value": "5", "page": 1, "coordinates": [],
                                     "word_coordinates": [box]}}],
    }
    assert parse_locations(args) == {
        "balance": Location(-1, ()),
        "transactions[0].credit": Location(1, ((0.1, 0.2, 0.3, 0.25),)),
    }
