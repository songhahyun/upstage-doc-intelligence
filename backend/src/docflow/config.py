"""Application settings (environment variables / .env).

The `.env` file is read from the repository root, whatever the working directory, and
relative paths in settings are resolved against the repository root too. Real environment
variables take precedence over `.env` (the Docker image sets absolute paths that way).
"""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

# backend/src/docflow/config.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[3]


def resolve_path(value: str) -> str:
    """A relative path is taken relative to the repository root; absolute paths are kept."""
    path = Path(value)
    return str(path if path.is_absolute() else (REPO_ROOT / path).resolve())


def resolve_database_url(value: str) -> str:
    """Make a relative SQLite file path absolute (repo-root based); other URLs are kept."""
    url = make_url(value)
    if url.get_backend_name() != "sqlite" or url.database in (None, "", ":memory:"):
        return value
    if Path(url.database).is_absolute():
        return value
    # Built by hand: render_as_string() would percent-encode a Windows drive colon.
    db_path = Path(resolve_path(url.database)).as_posix()
    query = value.partition("?")[2]
    return f"{url.drivername}:///{db_path}" + (f"?{query}" if query else "")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    # Upstage
    upstage_api_key: str = ""
    upstage_base_url: str = "https://api.upstage.ai"
    solar_model: str = "solar-mini-4-5"
    upstage_timeout_seconds: float = 60.0
    upstage_max_attempts: int = 3  # first try + retries on 429/5xx/timeouts
    upstage_retry_backoff_seconds: float = 0.5  # doubles after each retry
    upstage_extract_timeout_seconds: float = 120.0  # Information Extract is the slowest call
    # Requests per second, within the API limits (docs/api-notes.md §1-3); 0 turns a limit off.
    # Upstage counts per organization, so more API keys do not raise them.
    upstage_classify_rps: float = 1.5  # the API allows 100 per minute
    upstage_ocr_rps: float = 3.0
    upstage_extract_rps: float = 0.8  # the API allows 1 per second

    # Confidence thresholds (initial values; tune with evals).
    # No tau_ie: Information Extract confidence is "high"/"low" only (docs/api-notes.md §2).
    tau_cls: float = 0.90
    tau_ocr: float = 0.90

    # PII handling
    hmac_secret: str = ""
    hmac_key_version: int = 1

    # Storage (relative paths are relative to the repository root)
    database_url: str = "sqlite:///./data/docflow.db"
    blob_dir: str = "./data/blobs"
    blob_ttl_hours: int = 24

    # Upload limits (F1)
    max_upload_bytes: int = 10 * 1024 * 1024
    max_files_per_batch: int = 50

    # Runtime
    max_concurrency: int = 4  # documents processed at once, in the whole server process
    pricing_path: str = "./config/pricing.yaml"

    @field_validator("database_url")
    @classmethod
    def _resolve_database_url(cls, value: str) -> str:
        return resolve_database_url(value)

    @field_validator("blob_dir", "pricing_path")
    @classmethod
    def _resolve_paths(cls, value: str) -> str:
        return resolve_path(value)


@lru_cache
def get_settings() -> Settings:
    return Settings()
