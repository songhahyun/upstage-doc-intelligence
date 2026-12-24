"""Shared HTTP layer for Upstage APIs: auth header, timeout, retry with exponential backoff.

Feature: F8 (see docs/design.md)

Retries 429, 5xx, timeouts and network errors (up to `max_attempts`); other 4xx are not
retried. Every attempt is reported through `on_attempt` so the caller can write one
`api_calls` row per attempt.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})


@dataclass(frozen=True)
class CallAttempt:
    """One HTTP attempt, as recorded in `api_calls`."""

    provider: str
    endpoint: str
    attempt: int
    status: str  # "success" or "error"
    http_status: int | None
    latency_ms: int
    pages_billed: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None


OnAttempt = Callable[[CallAttempt], None]


class UpstageCallError(Exception):
    """The call could not be completed (no usable response after retries)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class UpstageHttp:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        *,
        client: httpx.Client | None = None,
        timeout_seconds: float = 60.0,
        max_attempts: int = 3,
        backoff_seconds: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._client = client
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep

    @property
    def client(self) -> httpx.Client:
        # Created on first use: building the TLS context is slow, and most app instances
        # (tests, an idle server) never call the API.
        if self._client is None:
            self._client = httpx.Client(timeout=self.timeout_seconds)
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()

    def post_json(
        self,
        path: str,
        body: dict[str, Any],
        *,
        endpoint: str,
        on_attempt: OnAttempt,
        is_ok: Callable[[httpx.Response], bool] = lambda r: r.is_success,
        pages_billed: int | None = None,
    ) -> httpx.Response:
        """POST and return the last response. Raises UpstageCallError if none arrived.

        `is_ok` decides whether a response counts as a successful call (some 4xx are
        outcomes, not failures). `pages_billed` is recorded for 2xx responses.
        """
        if not self.api_key:
            raise UpstageCallError("missing_api_key", "UPSTAGE_API_KEY is not set.")
        url = f"{self.base_url}{path}"
        headers = {"Authorization": f"Bearer {self.api_key}"}

        last_error: UpstageCallError | None = None
        for attempt in range(1, self.max_attempts + 1):
            if attempt > 1:
                self.sleep(self.backoff_seconds * 2 ** (attempt - 2))
            started = time.perf_counter()
            try:
                resp = self.client.post(url, json=body, headers=headers)
            except httpx.TimeoutException as exc:
                last_error = UpstageCallError("timeout", f"Request timed out: {exc}")
                on_attempt(self._failed(endpoint, attempt, started, "timeout"))
                continue
            except httpx.TransportError as exc:
                last_error = UpstageCallError("network_error", f"Network error: {exc}")
                on_attempt(self._failed(endpoint, attempt, started, "network_error"))
                continue

            ok = is_ok(resp)
            usage = _usage(resp) if resp.is_success else {}
            on_attempt(
                CallAttempt(
                    provider="upstage",
                    endpoint=endpoint,
                    attempt=attempt,
                    status="success" if ok else "error",
                    http_status=resp.status_code,
                    latency_ms=_elapsed_ms(started),
                    pages_billed=pages_billed if resp.is_success else None,
                    input_tokens=usage.get("prompt_tokens"),
                    output_tokens=usage.get("completion_tokens"),
                    error=None if ok else f"http_{resp.status_code}",
                )
            )
            if ok or resp.status_code not in RETRYABLE_STATUS or attempt == self.max_attempts:
                return resp
        assert last_error is not None
        raise last_error

    @staticmethod
    def _failed(endpoint: str, attempt: int, started: float, error: str) -> CallAttempt:
        return CallAttempt(
            provider="upstage",
            endpoint=endpoint,
            attempt=attempt,
            status="error",
            http_status=None,
            latency_ms=_elapsed_ms(started),
            error=error,
        )


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _usage(resp: httpx.Response) -> dict[str, int]:
    try:
        usage = resp.json().get("usage") or {}
    except (ValueError, AttributeError):
        return {}
    return {k: v for k, v in usage.items() if isinstance(v, int)}
