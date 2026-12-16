"""Display masking for PII (docs/design.md, F6)."""
from __future__ import annotations


def _is_hangul(token: str) -> bool:
    return all("\uac00" <= ch <= "\ud7a3" for ch in token)


def _mask_token(token: str) -> str:
    n = len(token)
    if n <= 1:
        return "*"
    if _is_hangul(token):
        if n == 2:
            return token[0] + "*"
        return token[0] + "*" * (n - 2) + token[-1]
    return token[0] + "*" * (n - 1)


def mask_name(name: str) -> str:
    return " ".join(_mask_token(token) for token in name.split())


def mask_account_number(number: str, visible: int = 4) -> str:
    """Keep the last `visible` alphanumeric characters; preserve separators."""
    total = sum(ch.isalnum() for ch in number)
    keep_from = max(total - visible, 0)
    seen = 0
    out = []
    for ch in number:
        if ch.isalnum():
            out.append(ch if seen >= keep_from else "*")
            seen += 1
        else:
            out.append(ch)
    return "".join(out)
