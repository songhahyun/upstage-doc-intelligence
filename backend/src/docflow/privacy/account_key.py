"""Pseudonymous account key: keyed one-way hash of the normalized account number.

This is HMAC-SHA256, not encryption: the raw number cannot be recovered from the key.
"""
from __future__ import annotations

import hashlib
import hmac
import re

_STRIP = re.compile(r"[\s\-\.]")


def normalize_account_number(raw: str) -> str:
    cleaned = _STRIP.sub("", raw).upper()
    if not cleaned:
        raise ValueError("account number is empty after normalization")
    return cleaned


def compute_account_key(
    account_number: str,
    *,
    secret: str,
    bank_name: str | None = None,
    include_bank: bool = False,
) -> str:
    if not secret:
        raise ValueError("HMAC secret must be configured")
    parts = [normalize_account_number(account_number)]
    if include_bank and bank_name:
        parts.append(" ".join(bank_name.casefold().split()))
    message = "\x1f".join(parts).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
