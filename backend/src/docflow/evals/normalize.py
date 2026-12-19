"""Re-export of docflow.domain.parsing, kept for the eval scorer and scripts."""
from docflow.domain.parsing import (  # noqa: F401
    amounts_equal,
    is_empty_amount,
    normalize_account,
    normalize_amount,
    normalize_date,
    normalize_name,
    normalize_text,
    similarity,
)
