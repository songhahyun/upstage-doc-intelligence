"""SQLAlchemy models: batches, documents, extracted_fields, review_tasks, accounts, transactions, api_calls, processing_events.

Feature: section 3 (see docs/design.md)

TODO:
- UNIQUE(account_id, txn_fingerprint) on transactions
- Index documents.file_sha256
"""
