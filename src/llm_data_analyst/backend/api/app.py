"""Application factory: `uvicorn llm_data_analyst.backend.api.app:create_api --factory`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from llm_data_analyst.backend.api.deps import get_settings
from llm_data_analyst.backend.api.errors import register_error_handlers
from llm_data_analyst.backend.api.routes import router
from llm_data_analyst.backend.data.store import DatasetStore


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    async with httpx.AsyncClient() as http_client:
        app.state.http_client = http_client
        app.state.store = DatasetStore(settings.max_datasets, settings.dataset_ttl_s)
        yield


def create_api() -> FastAPI:
    app = FastAPI(title="LLM data analyst", lifespan=_lifespan)
    register_error_handlers(app)
    app.include_router(router)
    return app
