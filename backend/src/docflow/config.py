"""Application settings (environment variables / .env)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Upstage
    upstage_api_key: str = ""
    upstage_base_url: str = "https://api.upstage.ai"
    solar_model: str = "solar-mini-4-5"

    # Confidence thresholds (initial values; tune with evals).
    # No tau_ie: Information Extract confidence is "high"/"low" only (docs/api-notes.md §2).
    tau_cls: float = 0.90
    tau_ocr: float = 0.85

    # PII handling
    hmac_secret: str = ""
    hmac_key_version: int = 1

    # Storage
    database_url: str = "sqlite:///./data/docflow.db"
    blob_dir: str = "./data/blobs"
    blob_ttl_hours: int = 24

    # Runtime
    max_concurrency: int = 4
    pricing_path: str = "../config/pricing.yaml"


@lru_cache
def get_settings() -> Settings:
    return Settings()
