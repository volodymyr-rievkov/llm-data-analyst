import re
import warnings
from pathlib import Path
from typing import Any

import gradio as gr
import pytest
from gradio.block_function import BlockFunction

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.assets import SAMPLE_CSV
from llm_data_analyst.frontend.errors import DatasetExpiredError, RequestFailedError
from llm_data_analyst.frontend.handlers import ChatEntry
from llm_data_analyst.frontend.ui import (
    CHAT_BUTTONS,
    CHAT_ELEM_ID,
    CHAT_HEIGHT,
    DATASET_STORAGE_KEY,
    DELETE_CACHE,
    PAGE_CSS,
    ask_for_ui,
    build_ui,
    clear_chat,
    load_for_ui,
    no_change,
    render_chat,
    reset_dataset,
    restore_for_ui,
)
from tests.shared.factories.config import FrontendSettingsFactory
from tests.shared.factories.frontend import AnswerFactory, ChartImageFactory, DatasetInfoFactory
from tests.unit.frontend.conftest import UI_MAX_BYTES

CYRILLIC = re.compile("[Ѐ-ӿ]")
API_KEY = "gsk_test"
QUESTION = "How many rows?"


def component(demo: gr.Blocks, kind: type, **attrs: Any) -> Any:
    (found,) = [
        c for c in demo.blocks.values() if isinstance(c, kind) and all(getattr(c, k) == v for k, v in attrs.items())
    ]
    return found


def file_bytes(path: Path) -> bytes:
    return path.read_bytes()


def event(demo: gr.Blocks, api_name: str) -> BlockFunction:
    (found,) = [fn for fn in demo.fns.values() if fn.api_name == api_name]
    return found


def steps_after(demo: gr.Blocks, fn: BlockFunction) -> list[BlockFunction]:
    return [f for f in demo.fns.values() if f.trigger_after == fn._id]


def lock_event(demo: gr.Blocks) -> BlockFunction:
    (found,) = [f for f in demo.fns.values() if f._id == event(demo, "ask").trigger_after]
    return found


def test_build_ui_returns_blocks_with_title_analytics_and_cache_cleanup(demo: gr.Blocks) -> None:
    assert isinstance(demo, gr.Blocks)
    assert demo.title == texts.PAGE_TITLE
    assert demo.analytics_enabled is False
    assert demo.delete_cache == DELETE_CACHE


def test_page_shows_title_and_description(demo: gr.Blocks) -> None:
    markdown = [c.value for c in demo.blocks.values() if isinstance(c, gr.Markdown)]
    assert texts.TITLE in markdown
    assert texts.DESCRIPTION in markdown


def test_key_box_is_a_password_field_with_a_link_to_get_a_key(demo: gr.Blocks) -> None:
    key_box = component(demo, gr.Textbox, label=texts.KEY_LABEL)
    assert key_box.type == "password"
    assert key_box.info == texts.KEY_INFO


def test_file_field_accepts_csv_files_by_path_and_shows_the_size_limit(demo: gr.Blocks) -> None:
    file = component(demo, gr.File, label=texts.upload_label(UI_MAX_BYTES))
    assert file.file_types == [".csv"]
    assert file.type == "filepath"


def test_sample_button_exists(demo: gr.Blocks) -> None:
    assert component(demo, gr.Button, value=texts.SAMPLE_BUTTON)


def test_dataset_info_is_hidden_at_the_start(demo: gr.Blocks) -> None:
    preview = component(demo, gr.Dataframe, label=texts.PREVIEW_LABEL)
    summary = [c for c in demo.blocks.values() if isinstance(c, gr.Markdown) and c.visible is False]
    assert preview.visible is False
    assert preview.interactive is False
    assert len(summary) == 1


def test_the_dataset_id_is_kept_under_a_fixed_storage_key() -> None:
    assert DATASET_STORAGE_KEY == "llm_data_analyst_dataset_id"


def test_the_page_keeps_the_dataset_id_in_one_browser_state(demo: gr.Blocks) -> None:
    state = component(demo, gr.BrowserState)
    assert state.storage_key == DATASET_STORAGE_KEY
    assert state.default_value is None


@pytest.mark.parametrize("api_name", ["load_dataset", "load_sample", "reset_dataset", "restore_dataset"])
def test_the_browser_state_is_the_first_output_of_the_dataset_events(demo: gr.Blocks, api_name: str) -> None:
    assert event(demo, api_name).outputs[0]._id == component(demo, gr.BrowserState)._id


def test_the_browser_state_is_the_third_input_and_second_output_of_ask(demo: gr.Blocks) -> None:
    fn = event(demo, "ask")
    state_id = component(demo, gr.BrowserState)._id
    assert fn.inputs[2]._id == state_id
    assert fn.outputs[1]._id == state_id


def test_chatbot_has_its_label_and_height(demo: gr.Blocks) -> None:
    chat = component(demo, gr.Chatbot, label=texts.CHAT_LABEL)
    assert chat.height == CHAT_HEIGHT


def test_chatbot_has_no_share_button(demo: gr.Blocks) -> None:
    chat = component(demo, gr.Chatbot, label=texts.CHAT_LABEL)
    assert chat.buttons == CHAT_BUTTONS
    assert "share" not in CHAT_BUTTONS
    assert "share" not in chat.buttons
    assert chat.elem_id == CHAT_ELEM_ID


def test_page_css_hides_share_clear_and_the_download_divider_and_gives_the_chart_title_its_own_line() -> None:
    assert PAGE_CSS == (
        "#chat button[aria-label='Share'], #chat button[aria-label='Clear'], #chat a.download-link::after "
        "{ display: none !important; } "
        "#chat label[data-testid='block-label'] { position: static !important; margin-bottom: var(--size-2); }"
    )


def test_question_box_and_buttons_exist(demo: gr.Blocks) -> None:
    question = component(demo, gr.Textbox, label=texts.QUESTION_LABEL)
    assert question.placeholder == texts.QUESTION_PLACEHOLDER
    assert component(demo, gr.Button, value=texts.SEND_BUTTON).variant == "primary"
    assert component(demo, gr.Button, value=texts.CLEAR_BUTTON)


def test_examples_are_the_example_questions(demo: gr.Blocks) -> None:
    (dataset,) = [c for c in demo.blocks.values() if isinstance(c, gr.Dataset)]
    assert [list(row) for row in dataset.samples] == texts.EXAMPLE_QUESTIONS
    assert any(CYRILLIC.search(row[0]) for row in texts.EXAMPLE_QUESTIONS)


def test_render_chat_shows_a_tool_call_as_a_collapsed_block() -> None:
    (message,) = render_chat([ChatEntry("assistant", "body", title="tool title")])

    assert message.role == "assistant"
    assert message.content == "body"
    assert message.metadata == {"title": "tool title", "status": "done"}


def test_render_chat_shows_a_chart_as_an_image_with_a_download_button(tmp_path: Path) -> None:
    png = tmp_path / "chart_1.png"
    png.write_bytes(ChartImageFactory.build().png)

    (message,) = render_chat([ChatEntry("assistant", "Sales", image_path=str(png))])

    image = message.content
    assert isinstance(image, gr.Image)
    assert image.label == "Sales"
    assert image.buttons == ["download", "fullscreen"]
    assert Path(image.value["path"]).name == "chart_1.png"


def test_render_chat_shows_plain_text_for_the_other_entries() -> None:
    messages = render_chat([ChatEntry("user", "hi"), ChatEntry("assistant", "hello")])

    assert [(m.role, m.content) for m in messages] == [("user", "hi"), ("assistant", "hello")]
    assert not any(m.metadata for m in messages)


def test_render_chat_of_nothing_is_empty() -> None:
    assert render_chat([]) == []


async def test_load_for_ui_returns_the_new_state_and_shows_the_dataset_info(backend: Any, csv_file: Path) -> None:
    info = DatasetInfoFactory.build()
    backend.upload_dataset.return_value = info

    values = await load_for_ui(str(csv_file), backend, UI_MAX_BYTES)

    dataset_id, conversation, chat, chatbot, summary, preview = values
    assert (dataset_id, conversation, chat, chatbot) == (info.dataset_id, [], [], [])
    assert summary["visible"] is True
    assert info.columns[0].name in summary["value"]
    assert preview["visible"] is True
    assert preview["value"]["headers"] == [c.name for c in info.columns]
    assert len(preview["value"]["data"]) == len(info.preview)


async def test_load_for_ui_shows_a_warning_and_changes_nothing(backend: Any, tmp_path: Path) -> None:
    not_csv = tmp_path / "data.txt"
    not_csv.write_text("x")

    with pytest.warns(UserWarning, match=re.escape(texts.MSG_NOT_CSV)):
        values = await load_for_ui(str(not_csv), backend, UI_MAX_BYTES)

    assert values == no_change(6)
    backend.upload_dataset.assert_not_called()


@pytest.mark.parametrize("dataset_id", [None, ""])
async def test_restore_for_ui_without_a_saved_id_changes_nothing_and_asks_nothing(
    backend: Any, dataset_id: str | None
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        values = await restore_for_ui(dataset_id, backend)

    assert values == no_change(6)
    backend.get_dataset.assert_not_called()


async def test_restore_for_ui_success_equals_a_load_of_the_same_dataset(backend: Any, csv_file: Path) -> None:
    info = DatasetInfoFactory.build(dataset_id="ds7")
    backend.get_dataset.return_value = info
    backend.upload_dataset.return_value = info

    values = await restore_for_ui("ds7", backend)

    assert values == await load_for_ui(str(csv_file), backend, UI_MAX_BYTES)
    backend.get_dataset.assert_awaited_once_with("ds7")


async def test_restore_for_ui_expired_dataset_warns_and_forgets_the_id(backend: Any) -> None:
    backend.get_dataset.side_effect = DatasetExpiredError(texts.MSG_DATASET_EXPIRED)

    with pytest.warns(UserWarning, match=re.escape(texts.MSG_DATASET_EXPIRED)):
        values = await restore_for_ui("ds1", backend)

    assert values == reset_dataset()


async def test_restore_for_ui_other_failure_warns_and_forgets_the_id(backend: Any) -> None:
    backend.get_dataset.side_effect = RequestFailedError(texts.MSG_GENERIC)

    with pytest.warns(UserWarning, match=re.escape(texts.MSG_GENERIC)):
        values = await restore_for_ui("ds1", backend)

    assert values == reset_dataset()


async def test_ask_for_ui_success_clears_the_question_and_appends_to_the_chat(backend: Any, charts_dir: Path) -> None:
    answer = AnswerFactory.build(steps=[], charts=[])
    backend.ask.return_value = answer
    old = ChatEntry("user", "earlier")

    values = await ask_for_ui(f" {QUESTION} ", API_KEY, "ds1", [], [old], backend, charts_dir)

    question, dataset_id, conversation, chat, chatbot, summary, preview = values
    assert question == ""
    assert dataset_id == "ds1"
    assert conversation == [
        {"role": "user", "content": QUESTION},
        {"role": "assistant", "content": answer.answer},
    ]
    assert chat == [old, ChatEntry("user", QUESTION), ChatEntry("assistant", answer.answer)]
    assert [m.content for m in chatbot] == ["earlier", QUESTION, answer.answer]
    assert summary == gr.update()
    assert preview == gr.update()


async def test_ask_for_ui_shows_a_warning_and_changes_nothing_when_the_request_fails(
    backend: Any, charts_dir: Path
) -> None:
    backend.ask.side_effect = RequestFailedError(texts.MSG_RATE_LIMITED)

    with pytest.warns(UserWarning, match=re.escape(texts.MSG_RATE_LIMITED)):
        values = await ask_for_ui(QUESTION, API_KEY, "ds1", [], [], backend, charts_dir)

    assert values == no_change(7)


async def test_ask_for_ui_shows_a_warning_and_changes_nothing_when_a_pre_check_fails(
    backend: Any, charts_dir: Path
) -> None:
    with pytest.warns(UserWarning, match=re.escape(texts.MSG_ENTER_KEY)):
        values = await ask_for_ui(QUESTION, "", "ds1", [], [], backend, charts_dir)

    assert values == no_change(7)
    backend.ask.assert_not_called()


async def test_ask_for_ui_expired_dataset_warns_and_returns_the_reset_values(backend: Any, charts_dir: Path) -> None:
    backend.ask.side_effect = DatasetExpiredError(texts.MSG_DATASET_EXPIRED)

    with pytest.warns(UserWarning, match=re.escape(texts.MSG_DATASET_EXPIRED)):
        values = await ask_for_ui(QUESTION, API_KEY, "ds1", [], [], backend, charts_dir)

    assert values == (
        QUESTION,
        None,
        [],
        [],
        [],
        gr.update(value="", visible=False),
        gr.update(value=None, visible=False),
    )


@pytest.mark.parametrize("count", [0, 1, 6])
def test_no_change_is_one_empty_update_per_output(count: int) -> None:
    assert no_change(count) == (gr.update(),) * count


def test_clear_chat_empties_the_conversation_and_the_chat() -> None:
    assert clear_chat() == ([], [], [])


def test_reset_dataset_forgets_the_dataset_and_hides_its_info() -> None:
    assert reset_dataset() == (
        None,
        [],
        [],
        [],
        gr.update(value="", visible=False),
        gr.update(value=None, visible=False),
    )


@pytest.mark.parametrize(
    "api_name", ["load_dataset", "load_sample", "reset_dataset", "restore_dataset", "ask", "clear_chat"]
)
def test_the_public_events_exist(demo: gr.Blocks, api_name: str) -> None:
    assert event(demo, api_name)


async def test_the_upload_callback_loads_the_uploaded_file(demo: gr.Blocks, backend: Any, csv_file: Path) -> None:
    fn = event(demo, "load_dataset")

    values = await fn.fn(str(csv_file))  # type: ignore[misc]

    assert values[0] == backend.upload_dataset.return_value.dataset_id
    backend.upload_dataset.assert_awaited_once_with(csv_file.name, file_bytes(csv_file))
    assert [t[1] for t in fn.targets] == ["upload"]


async def test_the_sample_callback_loads_the_bundled_csv(backend: Any, charts_dir: Path) -> None:
    demo = build_ui(backend, FrontendSettingsFactory.build(max_upload_bytes=10_000_000), charts_dir)
    fn = event(demo, "load_sample")

    values = await fn.fn()  # type: ignore[misc]

    assert values[0] == backend.upload_dataset.return_value.dataset_id
    backend.upload_dataset.assert_awaited_once_with(SAMPLE_CSV.name, file_bytes(SAMPLE_CSV))
    assert [t[1] for t in fn.targets] == ["click"]
    assert fn.inputs == []


def test_clearing_the_file_field_resets_the_dataset(demo: gr.Blocks) -> None:
    fn = event(demo, "reset_dataset")

    assert [t[1] for t in fn.targets] == ["clear"]
    assert fn.fn is not None
    assert fn.fn() == reset_dataset()


async def test_the_restore_event_runs_on_page_load_and_brings_the_dataset_back(demo: gr.Blocks, backend: Any) -> None:
    fn = event(demo, "restore_dataset")

    values = await fn.fn("ds1")  # type: ignore[misc]

    assert [t[1] for t in fn.targets] == ["load"]
    assert fn.show_progress == "hidden"
    assert fn.concurrency_limit is None
    assert [b._id for b in fn.inputs] == [component(demo, gr.BrowserState)._id]
    assert [b._id for b in fn.outputs] == [b._id for b in event(demo, "load_dataset").outputs]
    assert values[0] == backend.get_dataset.return_value.dataset_id
    backend.get_dataset.assert_awaited_once_with("ds1")


def test_the_clear_button_clears_the_chat(demo: gr.Blocks) -> None:
    fn = event(demo, "clear_chat")

    assert [t[1] for t in fn.targets] == ["click"]
    assert fn.fn is not None
    assert fn.fn() == clear_chat()


def test_ask_is_triggered_by_the_send_button_and_by_enter(demo: gr.Blocks) -> None:
    lock = lock_event(demo)
    send = component(demo, gr.Button, value=texts.SEND_BUTTON)
    question = component(demo, gr.Textbox, label=texts.QUESTION_LABEL)

    assert {(target[0], target[1]) for target in lock.targets} == {(send._id, "click"), (question._id, "submit")}


async def test_the_ask_callback_answers_the_question(demo: gr.Blocks, backend: Any) -> None:
    fn = event(demo, "ask")
    backend.ask.return_value = AnswerFactory.build(steps=[], charts=[])

    values = await fn.fn(QUESTION, API_KEY, "ds1", [], [])  # type: ignore[misc]

    assert values[0] == ""
    backend.ask.assert_awaited_once()
    assert [b._id for b in fn.inputs[:2]] == [
        component(demo, gr.Textbox, label=texts.QUESTION_LABEL)._id,
        component(demo, gr.Textbox, label=texts.KEY_LABEL)._id,
    ]
    assert len(fn.inputs) == 5
    assert len(fn.outputs) == 7


def test_users_are_not_queued_behind_each_other(demo: gr.Blocks) -> None:
    assert event(demo, "ask").concurrency_limit is None


def test_send_is_locked_before_ask_and_unlocked_after_it(demo: gr.Blocks) -> None:
    send = component(demo, gr.Button, value=texts.SEND_BUTTON)
    ask = event(demo, "ask")
    lock = lock_event(demo)
    unlocks = steps_after(demo, ask)

    assert lock.trigger_after is None
    assert lock.fn is not None
    assert lock.fn() == gr.update(interactive=False)
    assert [b._id for b in lock.outputs] == [send._id]
    for unlock in unlocks:
        assert unlock.fn is not None
        assert unlock.fn() == gr.update(interactive=True)
        assert [b._id for b in unlock.outputs] == [send._id]


def test_lock_and_unlock_are_private_and_the_lock_skips_the_queue(demo: gr.Blocks) -> None:
    lock = lock_event(demo)
    unlocks = steps_after(demo, event(demo, "ask"))

    assert lock.api_visibility == "private"
    assert lock.queue is False
    for unlock in unlocks:
        assert unlock.api_visibility == "private"


def test_send_is_unlocked_after_a_failed_question(demo: gr.Blocks) -> None:
    unlocks = steps_after(demo, event(demo, "ask"))

    assert len(unlocks) == 2
    (failure,) = [u for u in unlocks if u.trigger_only_on_failure is True]
    (then,) = [u for u in unlocks if u is not failure]
    assert then.trigger_only_on_success is False
    assert then.trigger_only_on_failure is False
