"""Shared helpers for the M0 probe scripts (throwaway; see docs/api-notes.md).

Reads UPSTAGE_API_KEY / UPSTAGE_BASE_URL from the environment or ./.env and saves
raw responses to data/fixtures/upstage/<api>_<sample>.json (gitignored: they hold
personal data from the sample documents).
Only the response body is saved, never request headers, so the key cannot leak.
"""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = REPO_ROOT / "data" / "fixtures" / "upstage"
TIMEOUT = httpx.Timeout(120.0)


def _load_dotenv() -> None:
    env_file = REPO_ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def settings() -> tuple[str, str]:
    """Return (api_key, base_url) or exit with a clear message."""
    _load_dotenv()
    key = os.environ.get("UPSTAGE_API_KEY", "")
    if not key:
        sys.exit("UPSTAGE_API_KEY is not set (environment or .env)")
    base = os.environ.get("UPSTAGE_BASE_URL", "https://api.upstage.ai").rstrip("/")
    return key, base


def data_url(path: Path) -> str:
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:application/octet-stream;base64,{encoded}"


def image_message(path: Path) -> list[dict]:
    """A chat `messages` list carrying one document, as Classify and IE expect."""
    return [
        {
            "role": "user",
            "content": [{"type": "image_url", "image_url": {"url": data_url(path)}}],
        }
    ]


def post_json(url: str, key: str, body: dict) -> httpx.Response:
    return httpx.post(
        url, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=TIMEOUT
    )


def save_fixture(api: str, sample: Path, response: httpx.Response) -> Path:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    out = FIXTURE_DIR / f"{api}_{sample.stem}.json"
    try:
        payload = response.json()
    except ValueError:
        payload = {"_non_json_body": response.text}
    record = {"_status": response.status_code, "_sample": sample.name, "body": payload}
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def tool_arguments(body: dict) -> dict | None:
    """Parse choices[0].message.tool_calls[0].function.arguments (string or dict)."""
    try:
        args = body["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
    except (KeyError, IndexError, TypeError):
        return None
    return json.loads(args) if isinstance(args, str) else args


def sample_paths(argv: list[str]) -> list[Path]:
    if not argv:
        sys.exit("usage: python scripts/<probe>.py IMAGE [IMAGE ...]")
    paths = [Path(a) for a in argv]
    missing = [p for p in paths if not p.is_file()]
    if missing:
        sys.exit(f"not found: {', '.join(map(str, missing))}")
    return paths
