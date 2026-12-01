"""Runtime settings from ANALYST_* environment variables, falling back to a local .env file."""

from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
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
    groq_base_url: str = "https://api.groq.com/openai/v1"
    model: str = Field(default="openai/gpt-oss-120b", min_length=1)
    reasoning_effort: Literal["low", "medium", "high", "none"] = "low"
    llm_timeout_s: float = Field(default=20, gt=0)
    agent_timeout_s: float = Field(default=45, gt=0)
    rate_limit_retry_max_s: float = Field(default=15, ge=0)
    max_steps: int = Field(default=6, gt=0)
    max_tool_calls_per_step: int = Field(default=4, gt=0)
    history_messages: int = Field(default=10, gt=0)
    max_message_chars: int = Field(default=2000, gt=0)
    answer_language_check: bool = True

    @field_validator("groq_base_url")
    @classmethod
    def _check_base_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            msg = "must be an http(s) URL with a host"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _check_timeout_order(self) -> Self:
        if self.agent_timeout_s < self.llm_timeout_s:
            msg = "agent_timeout_s must be at least llm_timeout_s"
            raise ValueError(msg)
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
