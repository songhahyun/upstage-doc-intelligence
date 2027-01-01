"""Shared HTTP layer for Upstage APIs: auth header, timeout, retry with exponential backoff.

Feature: F8 (see docs/design.md)

Retries 429, 5xx, timeouts and network errors (up to `max_attempts`); other 4xx are not
retried. A 429 says when to retry (`X-Upstage-RateLimit-Retry-After-*`); we wait until then,
and so do the other calls that share its `RateLimiter`. Every attempt is reported through `on_attempt` so the caller can write one
`api_calls` row per attempt. A `RateLimiter` spaces the attempts of one endpoint.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})
RETRY_AFTER_HEADERS = tuple(
    f"X-Upstage-RateLimit-Retry-After-{kind}" for kind in ("Requests", "Tokens", "Pages")
)
MAX_RETRY_AFTER_SECONDS = 60.0  # the longest limit window is a minute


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
    mode: str | None = None  # API mode, where the endpoint has one


OnAttempt = Callable[[CallAttempt], None]


class UpstageCallError(Exception):
    """The call could not be completed (no usable response after retries)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class RateLimiter:
    """Spaces calls at least 1/`per_second` apart, across threads. 0 means no limit."""

    def __init__(
        self,
        per_second: float,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.interval = 1.0 / per_second if per_second > 0 else 0.0
        self.sleep = sleep
        self.clock = clock
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        if not self.interval:
            return
        with self._lock:  # reserve a slot, then sleep outside the lock
            now = self.clock()
            start = max(now, self._next)
            self._next = start + self.interval
        if start > now:
            self.sleep(start - now)

    def hold(self, seconds: float) -> None:
        """Start no new call for `seconds` (the API said the limit is used up)."""
        with self._lock:
            self._next = max(self._next, self.clock() + seconds)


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
        now: Callable[[], float] = time.time,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._client = client
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep
        self.now = now  # wall clock: the API sends Unix timestamps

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
        mode: str | None = None,
        limiter: RateLimiter | None = None,
        timeout_seconds: float | None = None,
    ) -> httpx.Response:
        """POST a JSON body; see `_post`."""
        return self._post(
            path,
            {"json": body},
            endpoint=endpoint,
            on_attempt=on_attempt,
            is_ok=is_ok,
            pages_billed=lambda _r: pages_billed,
            mode=mode,
            limiter=limiter,
            timeout_seconds=timeout_seconds,
        )

    def post_file(
        self,
        path: str,
        data: dict[str, str],
        files: dict[str, tuple[str, bytes]],
        *,
        endpoint: str,
        on_attempt: OnAttempt,
        pages_billed: Callable[[httpx.Response], int | None],
        limiter: RateLimiter | None = None,
    ) -> httpx.Response:
        """POST multipart/form-data; see `_post`."""
        return self._post(
            path,
            {"data": data, "files": files},
            endpoint=endpoint,
            on_attempt=on_attempt,
            is_ok=lambda r: r.is_success,
            pages_billed=pages_billed,
            limiter=limiter,
        )

    def _post(
        self,
        path: str,
        content: dict[str, Any],
        *,
        endpoint: str,
        on_attempt: OnAttempt,
        is_ok: Callable[[httpx.Response], bool],
        pages_billed: Callable[[httpx.Response], int | None],
        mode: str | None = None,
        limiter: RateLimiter | None = None,
        timeout_seconds: float | None = None,
    ) -> httpx.Response:
        """POST and return the last response. Raises UpstageCallError if none arrived.

        `is_ok` decides whether a response counts as a successful call (some 4xx are
        outcomes, not failures). `pages_billed` is recorded for 2xx responses.
        """
        if not self.api_key:
            raise UpstageCallError("missing_api_key", "UPSTAGE_API_KEY is not set.")
        url = f"{self.base_url}{path}"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        timeout = timeout_seconds or self.timeout_seconds

        last_error: UpstageCallError | None = None
        retry_after = 0.0
        for attempt in range(1, self.max_attempts + 1):
            if attempt > 1:
                self.sleep(max(retry_after, self.backoff_seconds * 2 ** (attempt - 2)))
                retry_after = 0.0
            if limiter is not None:
                limiter.wait()
            started = time.perf_counter()
            try:
                resp = self.client.post(url, headers=headers, timeout=timeout, **content)
            except httpx.TimeoutException as exc:
                last_error = UpstageCallError("timeout", f"Request timed out: {exc}")
                on_attempt(self._failed(endpoint, attempt, started, "timeout", mode))
                continue
            except httpx.TransportError as exc:
                last_error = UpstageCallError("network_error", f"Network error: {exc}")
                on_attempt(self._failed(endpoint, attempt, started, "network_error", mode))
                continue

            if resp.status_code == 429:
                retry_after = _retry_after(resp, self.now())
                if limiter is not None:
                    limiter.hold(retry_after)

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
                    pages_billed=pages_billed(resp) if resp.is_success else None,
                    input_tokens=usage.get("prompt_tokens"),
                    output_tokens=usage.get("completion_tokens"),
                    error=None if ok else f"http_{resp.status_code}",
                    mode=mode,
                )
            )
            if ok or resp.status_code not in RETRYABLE_STATUS or attempt == self.max_attempts:
                return resp
        assert last_error is not None
        raise last_error

    @staticmethod
    def _failed(
        endpoint: str, attempt: int, started: float, error: str, mode: str | None
    ) -> CallAttempt:
        return CallAttempt(
            provider="upstage",
            endpoint=endpoint,
            attempt=attempt,
            status="error",
            http_status=None,
            latency_ms=_elapsed_ms(started),
            error=error,
            mode=mode,
        )


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _retry_after(resp: httpx.Response, now: float) -> float:
    """Seconds until the API accepts calls again; 0 if it did not say."""
    waits = [0.0]
    for name in RETRY_AFTER_HEADERS:
        value = resp.headers.get(name, "")
        if value.isascii() and value.isdigit():
            waits.append(int(value) - now)
    return min(max(waits), MAX_RETRY_AFTER_SECONDS)


def _usage(resp: httpx.Response) -> dict[str, int]:
    try:
        usage = resp.json().get("usage") or {}
    except (ValueError, AttributeError):
        return {}
    return {k: v for k, v in usage.items() if isinstance(v, int)}
