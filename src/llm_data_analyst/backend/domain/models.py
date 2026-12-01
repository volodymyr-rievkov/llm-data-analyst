"""Plain data types shared by the loader, the store and the tools. No pandas logic lives here."""

from dataclasses import dataclass, field
from typing import Any, Literal

import pandas as pd

from llm_data_analyst.backend.config import Settings

ColumnKind = Literal["number", "date", "boolean", "text"]


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    kind: ColumnKind


@dataclass(frozen=True)
class DatasetInfo:
    rows: int
    columns: list[ColumnInfo]
    preview: list[dict[str, Any]]


@dataclass(frozen=True)
class Chart:
    id: int
    title: str
    png: bytes


@dataclass(frozen=True)
class ToolOutput:
    text: str  # what the model reads
    summary: str  # one short line for the UI step trace
    charts: list[Chart] = field(default_factory=list)
    is_error: bool = False


@dataclass(frozen=True)
class ToolContext:
    df: pd.DataFrame
    settings: Settings
    chart_count: int = 0  # charts already made for the current question
