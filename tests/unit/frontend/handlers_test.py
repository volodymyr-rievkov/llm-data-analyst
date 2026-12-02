import json
from pathlib import Path
from typing import Any

import pytest

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.errors import DatasetExpiredError, InvalidInputError, RequestFailedError
from llm_data_analyst.frontend.handlers import (
    ARGS_MAX_CHARS,
    CHART_NAME_FALLBACK,
    CHART_NAME_MAX_CHARS,
    CHART_SUFFIX_CHARS,
    ELLIPSIS,
    ChatEntry,
    ask_question,
    chart_file_stem,
    format_tool_body,
    format_tool_title,
    load_dataset,
    restore_dataset,
    save_chart,
)
from tests.shared.factories.frontend import (
    AnswerFactory,
    ChartImageFactory,
    DatasetInfoFactory,
    ToolStepFactory,
)
from tests.shared.png import TINY_PNG, png_size
from tests.unit.frontend.conftest import MAX_BYTES

API_KEY = "gsk_handler_secret"
QUESTION = "How many rows?"


def exists(path: Path) -> bool:
    return path.exists()


def read(path: str) -> bytes:
    return Path(path).read_bytes()


# ---- load_dataset


async def test_load_rejects_a_non_csv_without_a_request(backend: Any, tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_bytes(b"a")

    with pytest.raises(InvalidInputError) as caught:
        await load_dataset(path, backend, MAX_BYTES)

    assert caught.value.message == texts.MSG_NOT_CSV
    backend.upload_dataset.assert_not_called()


async def test_load_accepts_an_upper_case_extension(backend: Any, tmp_path: Path) -> None:
    path = tmp_path / "DATA.CSV"
    path.write_bytes(b"a")

    await load_dataset(path, backend, MAX_BYTES)

    backend.upload_dataset.assert_awaited_once_with("DATA.CSV", b"a")


async def test_load_accepts_a_file_of_exactly_the_limit(backend: Any, csv_file: Path) -> None:
    await load_dataset(str(csv_file), backend, MAX_BYTES)

    backend.upload_dataset.assert_awaited_once_with("data.csv", b"a" * MAX_BYTES)


async def test_load_rejects_a_file_over_the_limit_without_a_request(backend: Any, csv_file: Path) -> None:
    with pytest.raises(InvalidInputError) as caught:
        await load_dataset(csv_file, backend, MAX_BYTES - 1)

    assert caught.value.message == texts.MSG_FILE_TOO_LARGE
    backend.upload_dataset.assert_not_called()


async def test_load_checks_the_extension_before_the_size(backend: Any, tmp_path: Path) -> None:
    path = tmp_path / "big.txt"
    path.write_bytes(b"a" * (MAX_BYTES + 1))

    with pytest.raises(InvalidInputError) as caught:
        await load_dataset(path, backend, MAX_BYTES)

    assert caught.value.message == texts.MSG_NOT_CSV


async def test_load_returns_summary_headers_and_rows(backend: Any, csv_file: Path) -> None:
    info = DatasetInfoFactory.build()
    backend.upload_dataset.return_value = info

    loaded = await load_dataset(csv_file, backend, MAX_BYTES)

    assert loaded.dataset_id == info.dataset_id
    assert loaded.summary == texts.dataset_summary(info.rows, [(c.name, c.kind) for c in info.columns])
    assert loaded.preview_headers == [c.name for c in info.columns]
    assert loaded.preview_rows == [["Lviv", 1], ["", 2]]


async def test_load_fills_a_missing_preview_key_with_an_empty_string(backend: Any, csv_file: Path) -> None:
    backend.upload_dataset.return_value = DatasetInfoFactory.build(preview=[{"city": "Lviv"}])

    loaded = await load_dataset(csv_file, backend, MAX_BYTES)

    assert loaded.preview_rows == [["Lviv", ""]]


async def test_load_passes_a_client_error_through(backend: Any, csv_file: Path) -> None:
    backend.upload_dataset.side_effect = RequestFailedError(texts.MSG_INVALID_CSV)

    with pytest.raises(RequestFailedError) as caught:
        await load_dataset(csv_file, backend, MAX_BYTES)

    assert caught.value.message == texts.MSG_INVALID_CSV


# ---- restore_dataset


async def test_restore_returns_what_load_would_build_from_the_same_info(backend: Any, csv_file: Path) -> None:
    info = DatasetInfoFactory.build(dataset_id="ds7")
    backend.get_dataset.return_value = info
    backend.upload_dataset.return_value = info

    restored = await restore_dataset("ds7", backend)

    assert restored == await load_dataset(csv_file, backend, MAX_BYTES)
    backend.get_dataset.assert_awaited_once_with("ds7")


async def test_restore_fills_a_missing_preview_key_with_an_empty_string(backend: Any) -> None:
    backend.get_dataset.return_value = DatasetInfoFactory.build(preview=[{"city": "Lviv"}])

    restored = await restore_dataset("ds1", backend)

    assert restored.preview_rows == [["Lviv", ""]]


@pytest.mark.parametrize(
    "error",
    [DatasetExpiredError(texts.MSG_DATASET_EXPIRED), RequestFailedError(texts.MSG_GENERIC)],
    ids=["expired", "failed"],
)
async def test_restore_passes_a_client_error_through_unchanged(backend: Any, error: RequestFailedError) -> None:
    backend.get_dataset.side_effect = error

    with pytest.raises(RequestFailedError) as caught:
        await restore_dataset("ds1", backend)

    assert caught.value is error


# ---- ask_question


async def ask(backend: Any, charts_dir: Path, **overrides: Any) -> Any:
    args: dict[str, Any] = {
        "question": QUESTION,
        "api_key": API_KEY,
        "dataset_id": "ds1",
        "conversation": [],
    } | overrides
    return await ask_question(
        args["question"], args["api_key"], args["dataset_id"], args["conversation"], backend, charts_dir
    )


@pytest.mark.parametrize("key", ["", " ", "\t\n"])
async def test_ask_rejects_a_blank_key_without_a_request(backend: Any, charts_dir: Path, key: str) -> None:
    with pytest.raises(InvalidInputError) as caught:
        await ask(backend, charts_dir, api_key=key)

    assert caught.value.message == texts.MSG_ENTER_KEY
    backend.ask.assert_not_called()


@pytest.mark.parametrize(
    "key",
    ["gsk_\u0430bc", "ключ", "gsk abc", "gsk\tabc", "gsk\nabc", "gsk\x00abc", "gsk\x7fabc"],
    ids=["cyrillic-lookalike", "cyrillic", "inner-space", "inner-tab", "inner-newline", "nul", "del"],
)
async def test_ask_rejects_a_malformed_key_without_a_request(backend: Any, charts_dir: Path, key: str) -> None:
    with pytest.raises(InvalidInputError) as caught:
        await ask(backend, charts_dir, api_key=key)

    assert caught.value.message == texts.MSG_CHECK_KEY
    backend.ask.assert_not_called()


@pytest.mark.parametrize("dataset_id", [None, ""])
async def test_ask_rejects_a_missing_dataset_without_a_request(
    backend: Any, charts_dir: Path, dataset_id: str | None
) -> None:
    with pytest.raises(InvalidInputError) as caught:
        await ask(backend, charts_dir, dataset_id=dataset_id)

    assert caught.value.message == texts.MSG_NO_DATASET
    backend.ask.assert_not_called()


@pytest.mark.parametrize("question", ["", " ", "\n\t "])
async def test_ask_rejects_a_blank_question_without_a_request(backend: Any, charts_dir: Path, question: str) -> None:
    with pytest.raises(InvalidInputError) as caught:
        await ask(backend, charts_dir, question=question)

    assert caught.value.message == texts.MSG_EMPTY_QUESTION
    backend.ask.assert_not_called()


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"api_key": "", "dataset_id": None, "question": ""}, texts.MSG_ENTER_KEY),
        ({"api_key": "ключ", "dataset_id": None, "question": ""}, texts.MSG_CHECK_KEY),
        ({"dataset_id": None, "question": ""}, texts.MSG_NO_DATASET),
    ],
    ids=["blank-key-first", "bad-key-before-dataset", "dataset-before-question"],
)
async def test_ask_checks_run_in_order(backend: Any, charts_dir: Path, overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(InvalidInputError) as caught:
        await ask(backend, charts_dir, **overrides)

    assert caught.value.message == message


async def test_ask_strips_the_question_and_the_key(backend: Any, charts_dir: Path) -> None:
    await ask(backend, charts_dir, question=f"  {QUESTION}\n", api_key=f"\n{API_KEY} ")

    backend.ask.assert_awaited_once_with("ds1", [{"role": "user", "content": QUESTION}], API_KEY)


async def test_ask_returns_the_conversation_grown_by_question_and_answer(backend: Any, charts_dir: Path) -> None:
    history = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}]
    backend.ask.return_value = AnswerFactory.build(answer="Two.", charts=[ChartImageFactory.build()])

    result = await ask(backend, charts_dir, conversation=history)

    assert result.conversation == [
        *history,
        {"role": "user", "content": QUESTION},
        {"role": "assistant", "content": "Two."},
    ]
    assert len(history) == 2


async def test_ask_returns_the_entries_in_order(backend: Any, charts_dir: Path) -> None:
    step = ToolStepFactory.build()
    failed = ToolStepFactory.build(tool="aggregate", is_error=True)
    chart = ChartImageFactory.build(id=3, title="By city")
    backend.ask.return_value = AnswerFactory.build(answer="Two.", steps=[step, failed], charts=[chart])

    result = await ask(backend, charts_dir)

    user, first, second, answer, image = result.entries
    assert user == ChatEntry("user", QUESTION)
    assert first == ChatEntry("assistant", format_tool_body(step), title=format_tool_title(step))
    assert second.title == format_tool_title(failed)
    assert answer == ChatEntry("assistant", "Two.")
    assert image.role == "assistant"
    assert image.text == "By city"
    assert image.title is None
    assert image.image_path is not None
    assert (
        Path(image.image_path).name
        == f"{chart_file_stem(chart.title)}_{Path(image.image_path).parent.name[:CHART_SUFFIX_CHARS]}.png"
    )
    assert read(image.image_path) == TINY_PNG
    assert len(result.entries) == 5


async def test_ask_without_steps_or_charts_has_two_entries(backend: Any, charts_dir: Path) -> None:
    backend.ask.return_value = AnswerFactory.build(answer="Two.", steps=[])

    result = await ask(backend, charts_dir)

    assert result.entries == [ChatEntry("user", QUESTION), ChatEntry("assistant", "Two.")]
    assert not exists(charts_dir)


async def test_ask_does_not_modify_the_given_conversation(backend: Any, charts_dir: Path) -> None:
    history = [{"role": "user", "content": "Hi"}]

    await ask(backend, charts_dir, conversation=history)

    assert history == [{"role": "user", "content": "Hi"}]
    sent = backend.ask.await_args.args[1]
    assert sent is not history


@pytest.mark.parametrize(
    "error", [RequestFailedError(texts.MSG_GENERIC), DatasetExpiredError(texts.MSG_DATASET_EXPIRED)]
)
async def test_ask_passes_a_client_error_through_and_saves_nothing(
    backend: Any, charts_dir: Path, error: Exception
) -> None:
    history = [{"role": "user", "content": "Hi"}]
    backend.ask.side_effect = error

    with pytest.raises(type(error)) as caught:
        await ask(backend, charts_dir, conversation=history)

    assert caught.value is error
    assert history == [{"role": "user", "content": "Hi"}]
    assert not exists(charts_dir)


# ---- formatting and saving


@pytest.mark.parametrize(("is_error", "title"), [(False, "🔧 aggregate"), (True, "⚠️ aggregate (error)")])
def test_tool_title(is_error: bool, title: str) -> None:
    assert format_tool_title(ToolStepFactory.build(tool="aggregate", is_error=is_error)) == title


def test_tool_body_has_sorted_unicode_args_and_the_summary() -> None:
    step = ToolStepFactory.build(args={"b": 1, "a": "Львів"}, summary="3 rows")

    assert format_tool_body(step) == '```json\n{"a": "Львів", "b": 1}\n```\n3 rows'


def test_tool_body_with_empty_args() -> None:
    assert format_tool_body(ToolStepFactory.build(args={}, summary="ok")) == "```json\n{}\n```\nok"


def test_tool_body_cuts_long_args_and_marks_the_cut() -> None:
    step = ToolStepFactory.build(args={"text": "x" * 1000})
    full = json.dumps(step.args, ensure_ascii=False, sort_keys=True)

    body = format_tool_body(step)

    assert f"```json\n{full[:ARGS_MAX_CHARS]}{ELLIPSIS}\n```" in body


def test_tool_body_keeps_args_of_exactly_the_limit() -> None:
    padding = ARGS_MAX_CHARS - len(json.dumps({"t": ""}))
    step = ToolStepFactory.build(args={"t": "x" * padding})

    assert len(json.dumps(step.args)) == ARGS_MAX_CHARS
    assert ELLIPSIS not in format_tool_body(step)


def test_save_chart_writes_a_png_named_after_the_title(charts_dir: Path) -> None:
    chart = ChartImageFactory.build(id=7)
    path = save_chart(chart, charts_dir)

    assert path.name == f"{chart_file_stem(chart.title)}_{path.parent.name[:CHART_SUFFIX_CHARS]}.png"
    assert path.parent.parent == charts_dir
    assert png_size(path.read_bytes()) == (1, 1)


def test_save_chart_uses_a_new_folder_for_the_same_id(charts_dir: Path) -> None:
    first = save_chart(ChartImageFactory.build(id=1), charts_dir)
    second = save_chart(ChartImageFactory.build(id=1), charts_dir)

    assert first.parent != second.parent
    assert first.name != second.name
    assert first.exists()
    assert second.exists()


@pytest.mark.parametrize(
    ("title", "stem"),
    [
        ("Orders per city", "orders_per_city"),
        ("Кількість по містах (2025)", "кількість_по_містах_2025"),
        ("📊 Sales!!", "sales"),
        ("", CHART_NAME_FALLBACK),
        ("   ", CHART_NAME_FALLBACK),
        ("!!! 📊 ???", CHART_NAME_FALLBACK),
    ],
)
def test_chart_file_stem(title: str, stem: str) -> None:
    assert chart_file_stem(title) == stem


def test_chart_file_stem_is_cut_without_a_trailing_separator() -> None:
    title = "a" * (CHART_NAME_MAX_CHARS - 1) + " bbb"

    stem = chart_file_stem(title)

    assert stem == "a" * (CHART_NAME_MAX_CHARS - 1)
    assert len(stem) <= CHART_NAME_MAX_CHARS
