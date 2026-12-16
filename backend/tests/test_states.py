from docflow.pipeline.states import (
    ALLOWED_TRANSITIONS,
    TERMINAL_STATES,
    can_transition,
)
from docflow.pipeline.states import DocumentStatus as S


def test_every_status_has_transitions_entry():
    assert set(ALLOWED_TRANSITIONS) == set(S)


def test_terminal_states():
    assert TERMINAL_STATES == {
        S.DUPLICATE_FILE,
        S.DONE_UNSUPPORTED,
        S.STORED,
        S.DISCARDED_DUPLICATE,
    }


def test_representative_transitions():
    assert can_transition(S.UPLOADED, S.DUPLICATE_FILE)
    assert can_transition(S.CLASSIFYING, S.CLASSIFICATION_REVIEW)
    assert can_transition(S.EXTRACTION_REVIEW, S.DISCARDED_DUPLICATE)
    assert not can_transition(S.STORED, S.EXTRACTING)
    assert not can_transition(S.DUPLICATE_FILE, S.CLASSIFYING)
