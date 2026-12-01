"""Runtime settings from ANALYST_* environment variables, falling back to a local .env file."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ANALYST_", env_file=".env", extra="ignore", frozen=True)

    max_upload_bytes: int = Field(default=5_000_000, gt=0)
    dataset_ttl_s: int = Field(default=1800, gt=0)
    max_datasets: int = Field(default=10, gt=0)
    max_preview_rows: int = Field(default=20, gt=0)
    max_result_rows: int = Field(default=50, gt=0)
    max_result_chars: int = Field(default=4000, gt=0)
    max_cell_chars: int = Field(default=100, gt=0)
    chart_top_n: int = Field(default=15, gt=0)
    scatter_max_points: int = Field(default=2000, gt=0)
    max_charts: int = Field(default=3, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
