"""UI-agnostic use cases: upload a dataset and ask a question. Raise `FrontendError`s."""

import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.client import BackendClient
from llm_data_analyst.frontend.errors import InvalidInputError
from llm_data_analyst.frontend.models import Answer, ChartImage, DatasetInfo, Message, ToolStep

ARGS_MAX_CHARS = 500
ELLIPSIS = "…"
CHART_NAME_FALLBACK = "chart"
CHART_NAME_MAX_CHARS = 40
CHART_SUFFIX_CHARS = 6


@dataclass(frozen=True)
class LoadedDataset:
    dataset_id: str
    summary: str
    preview_headers: list[str]
    preview_rows: list[list[Any]]


@dataclass(frozen=True)
class ChatEntry:
    """One chat bubble. `title` set = a collapsed tool call; `image_path` set = a chart (`text` is its title)."""

    role: Literal["user", "assistant"]
    text: str
    title: str | None = None
    image_path: str | None = None


@dataclass(frozen=True)
class AskResult:
    conversation: list[Message]
    entries: list[ChatEntry]  # only the new entries of this question


def _is_header_safe(key: str) -> bool:
    """A key must be visible ASCII without spaces, or it cannot travel in an HTTP header."""
    return key.isascii() and key.isprintable() and " " not in key


def _checked_key(api_key: str) -> str:
    key = api_key.strip()  # pasted keys often carry a trailing space or newline
    if not key:
        raise InvalidInputError(texts.MSG_ENTER_KEY)
    if not _is_header_safe(key):
        raise InvalidInputError(texts.MSG_CHECK_KEY)
    return key


def _preview_rows(info: DatasetInfo) -> list[list[Any]]:
    headers = [column.name for column in info.columns]
    return [["" if (value := row.get(name)) is None else value for name in headers] for row in info.preview]


def _loaded(info: DatasetInfo) -> LoadedDataset:
    summary = texts.dataset_summary(info.rows, [(c.name, c.kind) for c in info.columns])
    return LoadedDataset(info.dataset_id, summary, [c.name for c in info.columns], _preview_rows(info))


def _entries(text: str, answer: Answer, charts_dir: Path) -> list[ChatEntry]:
    steps = [ChatEntry("assistant", format_tool_body(s), title=format_tool_title(s)) for s in answer.steps]
    charts = [ChatEntry("assistant", c.title, image_path=str(save_chart(c, charts_dir))) for c in answer.charts]
    return [ChatEntry("user", text), *steps, ChatEntry("assistant", answer.answer), *charts]


def _read_checked(file: Path, max_bytes: int) -> bytes:
    if file.suffix.lower() != ".csv":
        raise InvalidInputError(texts.MSG_NOT_CSV)
    if file.stat().st_size > max_bytes:
        raise InvalidInputError(texts.MSG_FILE_TOO_LARGE)
    return file.read_bytes()


async def load_dataset(path: str | Path, client: BackendClient, max_bytes: int) -> LoadedDataset:
    file = Path(path)
    content = _read_checked(file, max_bytes)
    return _loaded(await client.upload_dataset(file.name, content))


async def restore_dataset(dataset_id: str, client: BackendClient) -> LoadedDataset:
    return _loaded(await client.get_dataset(dataset_id))


async def ask_question(  # noqa: PLR0913, PLR0917
    question: str,
    api_key: str,
    dataset_id: str | None,
    conversation: list[Message],
    client: BackendClient,
    charts_dir: Path,
) -> AskResult:
    key = _checked_key(api_key)
    if not dataset_id:
        raise InvalidInputError(texts.MSG_NO_DATASET)
    text = question.strip()
    if not text:
        raise InvalidInputError(texts.MSG_EMPTY_QUESTION)
    messages = [*conversation, {"role": "user", "content": text}]
    answer = await client.ask(dataset_id, messages, key)
    return AskResult(
        conversation=[*messages, {"role": "assistant", "content": answer.answer}],
        entries=_entries(text, answer, charts_dir),
    )


def format_tool_title(step: ToolStep) -> str:
    template = texts.TOOL_ERROR_TITLE if step.is_error else texts.TOOL_TITLE
    return template.format(tool=step.tool)


def format_tool_body(step: ToolStep) -> str:
    args = json.dumps(step.args, ensure_ascii=False, sort_keys=True)
    if len(args) > ARGS_MAX_CHARS:
        args = args[:ARGS_MAX_CHARS] + ELLIPSIS
    return texts.TOOL_BODY.format(args=args, summary=step.summary)


def chart_file_stem(title: str) -> str:
    """Lower-case words of the title joined by "_", cut to CHART_NAME_MAX_CHARS; CHART_NAME_FALLBACK if none."""
    words = re.findall(r"\w+", title.lower())
    stem = "_".join(words)[:CHART_NAME_MAX_CHARS].strip("_")
    return stem or CHART_NAME_FALLBACK


def save_chart(chart: ChartImage, charts_dir: Path) -> Path:
    """Saves the PNG in its own folder; the file is named after the title plus a short unique part."""
    folder = charts_dir / uuid.uuid4().hex
    folder.mkdir(parents=True)
    path = folder / f"{chart_file_stem(chart.title)}_{folder.name[:CHART_SUFFIX_CHARS]}.png"
    path.write_bytes(chart.png)
    return path
