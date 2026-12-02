"""Gradio page. Callbacks stay thin: the logic lives in `handlers`. See specs/frontend/SPEC.md."""

import functools
from pathlib import Path
from typing import Any, Literal

import gradio as gr

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.assets import SAMPLE_CSV
from llm_data_analyst.frontend.client import BackendClient
from llm_data_analyst.frontend.config import FrontendSettings
from llm_data_analyst.frontend.errors import DatasetExpiredError, FrontendError
from llm_data_analyst.frontend.handlers import ChatEntry, LoadedDataset, ask_question, load_dataset, restore_dataset
from llm_data_analyst.frontend.models import Message

CHAT_HEIGHT = 520
CHAT_BUTTONS: list[Literal["share", "copy", "copy_all"] | gr.Button] = ["copy", "copy_all"]
CHAT_ELEM_ID = "chat"
HIDDEN_CHAT_BUTTONS = ("Share", "Clear")  # aria-labels of Gradio's own chat buttons we hide (see SPEC)
DOWNLOAD_DIVIDER = f"#{CHAT_ELEM_ID} a.download-link::after"  # the divider Gradio draws right of the download link
CHART_TITLE = f"#{CHAT_ELEM_ID} label[data-testid='block-label']"  # the title Gradio floats over a chart image
PAGE_CSS = (
    ", ".join([*(f"#{CHAT_ELEM_ID} button[aria-label='{label}']" for label in HIDDEN_CHAT_BUTTONS), DOWNLOAD_DIVIDER])
    + " { display: none !important; } "
    + f"{CHART_TITLE} {{ position: static !important; margin-bottom: var(--size-2); }}"
)
DATASET_STORAGE_KEY = "llm_data_analyst_dataset_id"  # the browser storage entry that keeps the dataset id
DELETE_CACHE = (3600, 3600)  # Gradio cache cleanup: every hour, files older than an hour


def render_chat(entries: list[ChatEntry]) -> list[gr.ChatMessage]:
    return [_render_entry(entry) for entry in entries]


def _render_entry(entry: ChatEntry) -> gr.ChatMessage:
    if entry.title is not None:
        return gr.ChatMessage(role=entry.role, content=entry.text, metadata={"title": entry.title, "status": "done"})
    if entry.image_path is not None:
        image = gr.Image(value=entry.image_path, label=entry.text, buttons=["download", "fullscreen"])
        return gr.ChatMessage(role=entry.role, content=image)
    return gr.ChatMessage(role=entry.role, content=entry.text)


async def load_for_ui(path: str, client: BackendClient, max_bytes: int) -> tuple[Any, ...]:
    try:
        loaded = await load_dataset(path, client, max_bytes)
    except FrontendError as error:
        gr.Warning(error.message, title=texts.ERROR_TITLE)
        return no_change(6)
    return _dataset_values(loaded)


async def restore_for_ui(dataset_id: str | None, client: BackendClient) -> tuple[Any, ...]:
    if not dataset_id:
        return no_change(6)
    try:
        loaded = await restore_dataset(dataset_id, client)
    except DatasetExpiredError as error:
        gr.Warning(error.message)
        return reset_dataset()
    except FrontendError as error:
        gr.Warning(error.message, title=texts.ERROR_TITLE)
        return reset_dataset()
    return _dataset_values(loaded)


def _dataset_values(loaded: LoadedDataset) -> tuple[Any, ...]:
    table = {"headers": loaded.preview_headers, "data": loaded.preview_rows}
    return (
        loaded.dataset_id,
        [],
        [],
        [],
        gr.update(value=loaded.summary, visible=True),
        gr.update(value=table, visible=True),
    )


async def ask_for_ui(  # noqa: PLR0913, PLR0917
    question: str,
    api_key: str,
    dataset_id: str | None,
    conversation: list[Message],
    chat: list[ChatEntry],
    client: BackendClient,
    charts_dir: Path,
) -> tuple[Any, ...]:
    try:
        result = await ask_question(question, api_key, dataset_id, conversation, client, charts_dir)
    except DatasetExpiredError as error:
        gr.Warning(error.message)
        return (question, *reset_dataset())
    except FrontendError as error:
        gr.Warning(error.message, title=texts.ERROR_TITLE)
        return no_change(7)
    new_chat = [*chat, *result.entries]
    return ("", dataset_id, result.conversation, new_chat, render_chat(new_chat), gr.update(), gr.update())


def no_change(count: int) -> tuple[dict[str, Any], ...]:
    return (gr.update(),) * count


def clear_chat() -> tuple[list[Message], list[ChatEntry], list[gr.ChatMessage]]:
    return [], [], []


def reset_dataset() -> tuple[Any, ...]:
    return None, [], [], [], gr.update(value="", visible=False), gr.update(value=None, visible=False)


def build_ui(client: BackendClient, settings: FrontendSettings, charts_dir: Path) -> gr.Blocks:
    async def load_uploaded(path: str) -> tuple[Any, ...]:
        return await load_for_ui(path, client, settings.max_upload_bytes)

    async def load_sample() -> tuple[Any, ...]:
        return await load_for_ui(str(SAMPLE_CSV), client, settings.max_upload_bytes)

    async def ask(
        question: str, api_key: str, dataset_id: str | None, conversation: list[Message], chat: list[ChatEntry]
    ) -> tuple[Any, ...]:
        return await ask_for_ui(question, api_key, dataset_id, conversation, chat, client, charts_dir)

    demo = gr.Blocks(title=texts.PAGE_TITLE, analytics_enabled=False, delete_cache=DELETE_CACHE)
    with demo:
        gr.Markdown(texts.TITLE)
        gr.Markdown(texts.DESCRIPTION)
        key_box = gr.Textbox(label=texts.KEY_LABEL, type="password", info=texts.KEY_INFO)
        with gr.Row():
            file_field = gr.File(
                label=texts.upload_label(settings.max_upload_bytes), file_types=[".csv"], type="filepath"
            )
            sample_button = gr.Button(texts.SAMPLE_BUTTON)
        summary_md = gr.Markdown(visible=False)
        preview_df = gr.Dataframe(label=texts.PREVIEW_LABEL, interactive=False, visible=False)
        chatbot = gr.Chatbot(label=texts.CHAT_LABEL, height=CHAT_HEIGHT, buttons=CHAT_BUTTONS, elem_id=CHAT_ELEM_ID)
        question_box = gr.Textbox(label=texts.QUESTION_LABEL, placeholder=texts.QUESTION_PLACEHOLDER)
        with gr.Row():
            send_button = gr.Button(texts.SEND_BUTTON, variant="primary")
            clear_button = gr.Button(texts.CLEAR_BUTTON)
        gr.Examples(examples=texts.EXAMPLE_QUESTIONS, inputs=question_box)

        dataset_state = gr.BrowserState(None, storage_key=DATASET_STORAGE_KEY)
        conversation_state = gr.State([])
        chat_state = gr.State([])
        loaded_outputs = [dataset_state, conversation_state, chat_state, chatbot, summary_md, preview_df]

        file_field.upload(load_uploaded, inputs=file_field, outputs=loaded_outputs, api_name="load_dataset")
        sample_button.click(load_sample, outputs=loaded_outputs, api_name="load_sample")
        file_field.clear(reset_dataset, outputs=loaded_outputs, api_name="reset_dataset")
        demo.load(
            functools.partial(restore_for_ui, client=client),
            inputs=dataset_state,
            outputs=loaded_outputs,
            api_name="restore_dataset",
            show_progress="hidden",
            concurrency_limit=None,
        )

        # Lock Send while a question runs; unlock after a success (`.then`) and after an error (`.failure`).
        # See the frontend SPEC (Verified Gradio facts) for why both are needed.
        # Each user brings their own key, so questions need not wait for each other.
        lock = gr.on(
            [send_button.click, question_box.submit],
            lambda: gr.update(interactive=False),
            outputs=send_button,
            api_visibility="private",
            queue=False,
        )
        asked = lock.then(
            ask,
            inputs=[question_box, key_box, dataset_state, conversation_state, chat_state],
            outputs=[question_box, *loaded_outputs],
            api_name="ask",
            concurrency_limit=None,
        )

        def unlock_send() -> dict[str, Any]:
            return gr.update(interactive=True)

        asked.then(unlock_send, outputs=send_button, api_visibility="private")
        asked.failure(unlock_send, outputs=send_button, api_visibility="private")

        clear_button.click(clear_chat, outputs=[conversation_state, chat_state, chatbot], api_name="clear_chat")
    return demo
