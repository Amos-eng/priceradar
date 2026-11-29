"""Application settings, overridable via environment variables prefixed PRICERADAR_."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PRICERADAR_", env_file=".env", extra="ignore")

    database_url: str = "sqlite+aiosqlite:///./priceradar.db"

    # Poller
    poll_concurrency: int = Field(default=10, ge=1, le=100)
    request_timeout_s: float = Field(default=10.0, gt=0)
    max_retries: int = Field(default=3, ge=0, le=10)
    backoff_base_s: float = Field(default=0.5, ge=0)
    backoff_max_s: float = Field(default=30.0, gt=0)
    user_agent: str = "PriceRadar/0.1 (+https://example.invalid/priceradar)"

    # Analyzer
    ma_short_window: int = Field(default=5, ge=2)
    ma_long_window: int = Field(default=20, ge=2)
    zscore_window: int = Field(default=20, ge=3)
    zscore_threshold: float = Field(default=3.0, gt=0)
    pct_from_high_threshold: float = Field(default=10.0, gt=0, description="Alert when price is this % below its high")
    pct_from_low_threshold: float = Field(default=10.0, gt=0, description="Alert when price is this % above its low")
    min_points_for_analysis: int = Field(default=5, ge=2)


@lru_cache
def get_settings() -> Settings:
    return Settings()