"""UI settings from ANALYST_* environment variables, falling back to a local .env file."""

import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from llm_data_analyst.settings_utils import require_http_url


class FrontendSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ANALYST_", env_file=".env", extra="ignore", frozen=True)

    # None means the API runs in the same process and is called directly, whatever port the server uses.
    backend_url: Annotated[str, AfterValidator(require_http_url)] | None = None
    request_timeout_s: float = Field(default=55, gt=0)
    max_upload_bytes: int = Field(default=5_000_000, gt=0)


@lru_cache
def get_frontend_settings() -> FrontendSettings:
    return FrontendSettings()


def charts_dir() -> Path:
    return Path(tempfile.gettempdir()) / "llm_data_analyst_charts"
