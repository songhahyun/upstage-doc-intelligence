"""Shared async HTTP client: auth header, timeouts, retry with exponential backoff.

Feature: F8 (see docs/design.md)

TODO:
- Retry on 429/5xx/timeouts (max 3 attempts), no retry on other 4xx
- Call UsageRecorder for every attempt (latency, status, pages/tokens)
"""
