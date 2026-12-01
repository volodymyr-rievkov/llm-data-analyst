"""HTTP routes. Thin: validate, call the service, build the response."""

import asyncio
import base64
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, UploadFile

from llm_data_analyst.backend.agent.messages import clean_conversation
from llm_data_analyst.backend.api.deps import (
    AgentRunner,
    get_agent,
    get_api_key,
    get_llm_client,
    get_settings,
    get_store,
)
from llm_data_analyst.backend.api.schemas import (
    AnswerResponse,
    ChartOut,
    ColumnOut,
    DatasetResponse,
    ErrorResponse,
    HealthResponse,
    MessagesRequest,
    StepOut,
)
from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.data.loader import load_csv
from llm_data_analyst.backend.data.store import DatasetStore
from llm_data_analyst.backend.data.summary import describe_dataset
from llm_data_analyst.backend.domain.models import AgentResult, ChatMessage
from llm_data_analyst.backend.llm.client import LLMClient

router = APIRouter()

_UPLOAD_ERRORS: dict[int | str, dict[str, Any]] = {413: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}
_ASK_ERRORS: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 404, 422, 429, 502, 504)
}


@router.get("/api/health")
async def health() -> HealthResponse:
    return HealthResponse()


@router.post("/api/v1/datasets", responses=_UPLOAD_ERRORS)
async def upload_dataset(
    file: Annotated[UploadFile, File()],
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[DatasetStore, Depends(get_store)],
) -> DatasetResponse:
    raw = await file.read(settings.max_upload_bytes + 1)
    df = await asyncio.to_thread(load_csv, raw, settings.max_upload_bytes)
    info = describe_dataset(df)
    return DatasetResponse(
        dataset_id=store.add(df),
        rows=info.rows,
        columns=[ColumnOut(name=c.name, kind=c.kind) for c in info.columns],
        preview=info.preview,
    )


@router.post("/api/v1/datasets/{dataset_id}/messages", responses=_ASK_ERRORS)
async def ask_question(  # noqa: PLR0913, PLR0917
    dataset_id: str,
    body: MessagesRequest,
    api_key: Annotated[str, Depends(get_api_key)],
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[DatasetStore, Depends(get_store)],
    llm: Annotated[LLMClient, Depends(get_llm_client)],
    agent: Annotated[AgentRunner, Depends(get_agent)],
) -> AnswerResponse:
    messages = [ChatMessage(role=m.role, content=m.content) for m in body.messages]
    conversation = clean_conversation(messages, settings)
    df = store.get(dataset_id)
    return _answer_response(await agent(llm, api_key, df, conversation, settings))


def _answer_response(result: AgentResult) -> AnswerResponse:
    return AnswerResponse(
        answer=result.answer,
        steps=[StepOut(tool=s.tool, args=s.args, summary=s.summary, is_error=s.is_error) for s in result.steps],
        charts=[
            ChartOut(id=c.id, title=c.title, png_base64=base64.b64encode(c.png).decode("ascii")) for c in result.charts
        ],
    )
