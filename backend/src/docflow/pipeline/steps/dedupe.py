"""File-hash duplicate check (before any API call) and preliminary content-duplicate check.

Feature: F1 (see docs/design.md)

TODO:
- Match file_sha256 against non-failed documents
- Return DuplicateInfo incl. cost_saved_usd
- Preliminary overlap check from extracted values (advisory)
"""
