"""Frontend-owned models of the backend responses."""

import base64
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

Message = dict[str, str]  # {"role": "user" | "assistant", "content": "..."}


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")


class ColumnSummary(_Model):
    name: str
    kind: str


class DatasetInfo(_Model):
    dataset_id: str
    rows: int
    columns: list[ColumnSummary]
    preview: list[dict[str, Any]]


class ToolStep(_Model):
    tool: str
    args: dict[str, Any]
    summary: str
    is_error: bool


class ChartImage(_Model):
    id: int
    title: str
    png: bytes = Field(validation_alias="png_base64")

    @field_validator("png", mode="before")
    @classmethod
    def _decode(cls, value: object) -> bytes:
        """Strict base64. Pydantic turns only ValueError into a validation error, hence not TypeError."""
        if not isinstance(value, str):
            msg = "png_base64 must be a string"
            raise ValueError(msg)  # noqa: TRY004
        return base64.b64decode(value, validate=True)


class Answer(_Model):
    answer: str
    steps: list[ToolStep]
    charts: list[ChartImage]
