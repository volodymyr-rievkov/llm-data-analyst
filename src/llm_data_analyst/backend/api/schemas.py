"""HTTP request and response shapes. Field rules are in specs/agent-api/SPEC.md."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, StringConstraints

from llm_data_analyst.backend.domain.models import ColumnKind


class MessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class MessagesRequest(BaseModel):
    messages: list[MessageIn]


class ColumnOut(BaseModel):
    name: str
    kind: ColumnKind


class DatasetResponse(BaseModel):
    dataset_id: str
    rows: int
    columns: list[ColumnOut]
    preview: list[dict[str, Any]]


class StepOut(BaseModel):
    tool: str
    args: dict[str, Any]
    summary: str
    is_error: bool


class ChartOut(BaseModel):
    id: int
    title: str
    png_base64: str


class AnswerResponse(BaseModel):
    answer: str
    steps: list[StepOut]
    charts: list[ChartOut]


class ErrorResponse(BaseModel):
    code: str
    detail: str


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
