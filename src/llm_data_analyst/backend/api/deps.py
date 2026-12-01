"""FastAPI dependency providers; override them in tests via `app.dependency_overrides`."""

from collections.abc import Awaitable, Callable
from typing import Annotated

import httpx
import pandas as pd
from fastapi import Depends, Header, Request

from llm_data_analyst.backend.agent.loop import run_agent
from llm_data_analyst.backend.config import Settings, get_settings
from llm_data_analyst.backend.data.store import DatasetStore
from llm_data_analyst.backend.domain.errors import InvalidApiKeyError, MissingApiKeyError
from llm_data_analyst.backend.domain.models import AgentResult, ChatMessage
from llm_data_analyst.backend.llm.client import LLMClient
from llm_data_analyst.backend.llm.groq import GroqClient

AgentRunner = Callable[[LLMClient, str, pd.DataFrame, list[ChatMessage], Settings], Awaitable[AgentResult]]

__all__ = [
    "AgentRunner",
    "get_agent",
    "get_api_key",
    "get_http_client",
    "get_llm_client",
    "get_settings",
    "get_store",
]


def get_http_client(request: Request) -> httpx.AsyncClient:
    client: httpx.AsyncClient = request.app.state.http_client
    return client


def get_store(request: Request) -> DatasetStore:
    store: DatasetStore = request.app.state.store
    return store


def get_llm_client(
    settings: Annotated[Settings, Depends(get_settings)],
    http: Annotated[httpx.AsyncClient, Depends(get_http_client)],
) -> LLMClient:
    effort = None if settings.reasoning_effort == "none" else settings.reasoning_effort
    return GroqClient(
        http,
        base_url=settings.groq_base_url,
        model=settings.model,
        timeout=settings.llm_timeout_s,
        reasoning_effort=effort,
        max_retry_wait_s=settings.rate_limit_retry_max_s,
    )


def get_api_key(x_groq_api_key: Annotated[str | None, Header()] = None) -> str:
    """The stripped key. Missing or blank raises `MissingApiKeyError`, non-ASCII raises `InvalidApiKeyError`."""
    key = (x_groq_api_key or "").strip()
    if not key:
        raise MissingApiKeyError
    if not key.isascii():
        raise InvalidApiKeyError
    return key


def get_agent() -> AgentRunner:
    return run_agent
