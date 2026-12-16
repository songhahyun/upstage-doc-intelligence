"""Per-document state machine runner with batch fan-out (bounded concurrency).

Feature: F1-F7 (see docs/design.md)

TODO:
- Resume documents from persisted state after a restart
- Record processing_events per stage
"""
