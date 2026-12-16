"""Mask PII, upsert account, insert transactions idempotently.

Feature: F7 (see docs/design.md)

TODO:
- ON CONFLICT DO NOTHING on (account_id, txn_fingerprint)
- Write rows_inserted / rows_skipped_duplicate and duplicate_kind
- Delete blob and image after commit
"""
