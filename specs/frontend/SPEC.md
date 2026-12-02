# Frontend spec: Gradio UI and the single-process app

## Purpose
A web page where a user pastes a Groq API key, uploads a CSV (or loads a built-in sample), and chats with the agent.
The chat shows which tools the agent called (collapsed), the answer, and any charts, each with a download button.
Step 3 of 4 (`data-tools` → `agent-api` → `frontend` → `deploy`). Steps 1–2 and `answer-quality` are merged into `master`;
this branch is rebased onto it. The brief asks for Gradio, a short description of the service on the page, and a key field
so the key is never in code.

This SPEC is the source of truth for the frontend. Names, texts and values in code blocks and tables are exact: copy them.

## Backend contract (as built on `master`; do not re-derive)
The frontend talks to the backend **only over HTTP** and **never imports** from `llm_data_analyst.backend` (only
`main.py`, the wiring, does). Tests may import backend code (schemas, settings, `create_api`).
- `POST /api/v1/datasets`: multipart, one file field `file`. `200`
  `{"dataset_id": str, "rows": int, "columns": [{"name": str, "kind": "number"|"date"|"boolean"|"text"}], "preview": [{<column>: value|null}, ...]}`.
  `preview` holds the first 5 rows; dates are ISO strings (`2025-04-25T00:00:00`), empty cells are `null`.
- `POST /api/v1/datasets/{dataset_id}/messages`: header `X-Groq-Api-Key`, body
  `{"messages": [{"role": "user"|"assistant", "content": str}, ...]}` (last one `user`). `200`
  `{"answer": str, "steps": [{"tool": str, "args": object, "summary": str, "is_error": bool}], "charts": [{"id": int, "title": str, "png_base64": str}]}`.
  The backend keeps only the last `HISTORY_MESSAGES` (10) messages, cuts older ones, and rejects a last message over
  `MAX_MESSAGE_CHARS` (2000). The answer is already in the language of the question (backend language check).
- `GET /api/v1/datasets/{dataset_id}` → `200` with the same body as the upload; `404 dataset_not_found` when gone. No
  key. Added by `specs/restore-dataset/SPEC.md`.
- `GET /api/health` → `{"status": "ok"}`.
- Every error body is `{"code": str, "detail": str}`. Codes: `file_too_large` 413, `invalid_csv` 422, `dataset_not_found`
  404, `invalid_request` 422, `invalid_messages` 422, `message_too_long` 422, `missing_api_key` 401, `invalid_api_key` 401,
  `rate_limited` 429 (with header `Retry-After: <whole seconds>` when the wait is known), `provider_error` 502,
  `provider_timeout` 504, `agent_timeout` 504, `not_found` 404, `method_not_allowed` 405, `http_error`, `internal_error` 500.
- The backend app (`create_api()`) creates its HTTP client and dataset store in its **lifespan**. `httpx.ASGITransport`
  does not run a lifespan: an in-process test must enter `app.router.lifespan_context(app)` (or use
  `with TestClient(app)`), as lab 8 does.
- `AGENT_TIMEOUT_S` default is **45** s for the whole question (Groq 429 retry waits and the language check included).

## Verified Gradio facts (Gradio 6.32.0, the latest release; checked by a spike on 2026-12-01; do not re-derive)
- `gr.ChatMessage(role=..., content=..., metadata={"title": ..., "status": "done"})` shows a collapsible block that starts
  **closed** (`status: "done"`).
- A chat message can hold a component: `gr.ChatMessage(content=gr.Image(value=<png path>, label=..., buttons=["download", "fullscreen"]))`.
  Building the `gr.Image` copies the file into Gradio's cache at once (folder named by content hash, **file name kept**,
  so the download has the name `save_chart` gave the file). The copy survives deleting the original.
- **Share buttons (browser check, 2026-12-02):** `gr.Chatbot` shows `["share", "copy", "copy_all"]` by default; "share"
  posts to Hugging Face Spaces discussions and only works there ("Must be on Spaces" elsewhere). The page never shows it.
- **Chat message buttons (browser check after S8, 2026-12-02; checked in `templates/frontend/assets/Index-*.js` of the
  chatbot):** a message holding a component (our chart image) gets its own button bar: download (shown when the
  chatbot's `allow_file_downloads`, default `True`) and share, which 6.32.0 **hard-codes on** (`show_share_button: true`);
  no option turns it off. Inside a message the image's own `buttons` are replaced by `["fullscreen"]`, so the visible
  download is the message one. The chatbot toolbar always draws a "Clear" button (no option); it empties only the
  chatbot's own value and fires `clear`, not our `conversation_state`/`chat_state`, so after it the next question would
  bring the old chat back. Both buttons render as `<button class="icon-button" aria-label="<label>" title="<label>">`;
  with the English page (see "UI language") the labels are exactly `Share` and `Clear`. So the page hides both with CSS
  scoped to the chatbot's `elem_id`. `gr.mount_gradio_app(..., css=...)` sets `blocks.css`, which `GET /config` returns as
  `"css"`.
- **Download divider (browser check after S9, 2026-12-02; `templates/frontend/assets/src-*.css`):** the button bar draws a
  1px divider as `a.download-link:not(:last-child)::after` (and the same for `button`). A button hidden with
  `display: none` still counts for `:last-child`, so after hiding Share a stray "|" stays right of the download link.
  `#chat a.download-link::after { display: none }` removes it (the id makes it win over Gradio's scoped rule). The download
  link is `<a class="download-link" ...>`.
- **Chart title (browser check after S10, 2026-12-02; `templates/frontend/assets/src-*.css`):** the `label` of the `gr.Image`
  in a chart message is drawn as `<label data-testid="block-label" class="float ...">`, and Gradio's rule
  `label.float { position: absolute; top/left: var(--block-label-margin) }` puts it on top of the picture, covering its upper
  part. `#chat label[data-testid='block-label'] { position: static !important; margin-bottom: var(--size-2); }` makes it a
  normal line above the image with a gap (the id and `!important` make it win over Gradio's scoped rule).
- **Never read the chatbot value back as an input**: its preprocess re-opens images from the original paths and fails
  when they are gone. The page keeps its own chat state (plain data) and re-renders the chatbot from it.
- `gr.File` events: `change`, `select`, `clear`, `upload`, `delete`, `download`. We use `upload` (user upload only) and
  `clear` (user clicked ×). A sample button is used instead of `gr.Examples` on the file field.
- `gr.update(...)` returns a plain dict (`{"__type__": "update", ...}`); `gr.update()` with no arguments changes nothing.
- `gr.Dataframe` accepts `{"headers": [...], "data": [[...], ...]}`.
- `gr.Warning(msg)` outside a running event only emits a Python `UserWarning` (tests can catch it with `pytest.warns`).
- `gr.on(triggers=[button.click, textbox.submit], ...)` registers one function for both triggers.
- **Correction (browser check, 2026-12-02):** despite its docstring, `.then(...)` does **not** run when the previous
  queued step raised (for example `gr.Error`). The browser code of 6.32.0 (`templates/frontend/assets/Blocks-*.js`) runs only
  the `.failure(...)` steps after an error and runs `.success(...)` and `.then(...)` steps after a success. So a step that must
  run in both cases is registered twice: once with `.then(...)` and once with `.failure(...)`. Exactly one of them runs.
- **Error box (browser check, 2026-12-02):** when an event raises (`gr.Error` included), Gradio covers **every output
  component** of that event with an "Error" box (status tracker) that stays until the user closes it. Only
  `show_progress="hidden"` removes it, and that also removes the progress indicator. So the page callbacks never raise for
  an expected problem: they show a toast with `gr.Warning(message, title=...)` and return "no change" for every output.
  `gr.update()` (no arguments) as the value of a `gr.State` output leaves the state unchanged.
- **UI language (browser check, 2026-12-02):** Gradio translates its own built-in texts (file drop zone, "Error", ...)
  into the browser language. 6.32.0 reads it **only** from `navigator.language` when the page starts
  (`setupi18n` in `templates/frontend/assets/core-*.js`); there is no server option, and `head=` HTML is added by the page
  script after the language is chosen, so it cannot change it. The page HTML (`templates/frontend/index.html`) has a plain
  `<head>` tag and loads the Gradio bundle as a `<script type="module">`, which runs after inline classic scripts.
- `gr.Blocks(title=..., analytics_enabled=False, delete_cache=(frequency_s, age_s))`. `gr.mount_gradio_app` wraps the parent
  app's lifespan and runs the Gradio lifespan (cache cleanup) inside it.
- Whether the browser shows the `download` button of an image **inside a chat message** cannot be checked without a
  browser. The student checks it (Acceptance 3). If it is missing, plan session S5 adds a fallback; nothing else changes.

## Page (English UI; top to bottom)
1. `gr.Markdown(texts.TITLE)` and `gr.Markdown(texts.DESCRIPTION)`.
2. Key: `gr.Textbox(label=texts.KEY_LABEL, type="password", info=texts.KEY_INFO)`.
3. A row: file field `gr.File(label=texts.upload_label(max_upload_bytes), file_types=[".csv"], type="filepath")` and
   `gr.Button(texts.SAMPLE_BUTTON)`.
4. Dataset info, hidden until a dataset is loaded: `gr.Markdown(visible=False)` (summary) and
   `gr.Dataframe(label=texts.PREVIEW_LABEL, interactive=False, visible=False)` (preview).
5. `gr.Chatbot(label=texts.CHAT_LABEL, height=CHAT_HEIGHT, buttons=CHAT_BUTTONS, elem_id=CHAT_ELEM_ID)` with
   `CHAT_BUTTONS = ["copy", "copy_all"]` (no "share"; see "Verified Gradio facts" → Share buttons). `PAGE_CSS` hides the
   chat's own "Share" (on chart messages) and "Clear" buttons; the page's "Clear chat" button is the only way to clear.
6. Question box `gr.Textbox(label=texts.QUESTION_LABEL, placeholder=texts.QUESTION_PLACEHOLDER)`, then a row with
   `gr.Button(texts.SEND_BUTTON, variant="primary")` and `gr.Button(texts.CLEAR_BUTTON)`.
7. `gr.Examples(examples=texts.EXAMPLE_QUESTIONS, inputs=question_box)`.

State (never shown): `dataset_state` (`str | None`, the dataset id) is a `gr.BrowserState` that survives a reload (see
`specs/restore-dataset/SPEC.md`); `conversation_state` (`list[Message]`, text only) and `chat_state`
(`list[ChatEntry]`, what the chatbot shows) are per-session `gr.State`.

## Texts (`frontend/texts.py`; all user-facing text lives here)
```python
PAGE_TITLE = "LLM Data Analyst"
TITLE = "# LLM Data Analyst"
DESCRIPTION = (
    "Upload a CSV file and ask questions about it in plain language, in any language. "
    "The agent answers by calling fixed analysis tools on your table and can draw charts; it never runs code. "
    "Your Groq API key is sent with each question and is never stored. "
    "Reloading the page brings your dataset back while the server still holds it, but starts a new chat."
)
KEY_LABEL = "Groq API key"
KEY_URL = "https://console.groq.com/keys"
KEY_INFO = f"Don't have one? [Get a free key]({KEY_URL})."  # Gradio renders `info` as Markdown, so this is a real link
SAMPLE_BUTTON = "Load sample data"
PREVIEW_LABEL = "First rows"
CHAT_LABEL = "Chat"
QUESTION_LABEL = "Your question"
QUESTION_PLACEHOLDER = "For example: How many orders came from each city?"
SEND_BUTTON = "Send"
CLEAR_BUTTON = "Clear chat"
EXAMPLE_QUESTIONS = [
    ["How many orders came from each city?"],
    ["What share of orders was returned in each city?"],
    ["Show a bar chart of the number of orders per category, split by payment method."],
    ["Draw a line chart of the total quantity sold per month."],
    ["Чи є незвичайні значення в кількості товару (quantity)?"],
]

TOOL_TITLE = "🔧 {tool}"
TOOL_ERROR_TITLE = "⚠️ {tool} (error)"
TOOL_BODY = "```json\n{args}\n```\n{summary}"

ERROR_TITLE = "Error"

MSG_ENTER_KEY = "Enter your Groq API key first."
MSG_CHECK_KEY = "Check your Groq API key."
MSG_NO_DATASET = "Upload a CSV file or load the sample data first."
MSG_EMPTY_QUESTION = "Enter a question first."
MSG_NOT_CSV = "Please upload a .csv file."
MSG_FILE_TOO_LARGE = "The file is too large. Use a smaller CSV."
MSG_INVALID_CSV = "The file could not be read as a CSV table."
MSG_DATASET_EXPIRED = "Your data session expired. Upload the file again."
MSG_TOO_LONG = "The question is too long. Shorten it and try again."
MSG_RATE_LIMITED = "Groq rate limit reached. Wait a minute and try again."
MSG_RATE_LIMITED_WAIT = "Groq rate limit reached. Wait {seconds} s and try again."
MSG_PROVIDER_ERROR = "Groq had a problem. Try again."
MSG_PROVIDER_TIMEOUT = "Groq took too long to answer. Try again."
MSG_AGENT_TIMEOUT = "The analysis took too long. Try a simpler question."
MSG_GENERIC = "Something went wrong. Please try again."

ERROR_MESSAGES = {
    "missing_api_key": MSG_CHECK_KEY,
    "invalid_api_key": MSG_CHECK_KEY,
    "file_too_large": MSG_FILE_TOO_LARGE,
    "invalid_csv": MSG_INVALID_CSV,
    "dataset_not_found": MSG_DATASET_EXPIRED,
    "message_too_long": MSG_TOO_LONG,
    "rate_limited": MSG_RATE_LIMITED,
    "provider_error": MSG_PROVIDER_ERROR,
    "provider_timeout": MSG_PROVIDER_TIMEOUT,
    "agent_timeout": MSG_AGENT_TIMEOUT,
}


def upload_label(max_bytes: int) -> str:
    return f"CSV file (up to {max_bytes / 1_000_000:g} MB)"


def dataset_summary(rows: int, columns: list[tuple[str, str]]) -> str:
    """`columns` holds (name, kind) pairs."""
    row_word = "row" if rows == 1 else "rows"
    column_word = "column" if len(columns) == 1 else "columns"
    listed = ", ".join(f"{name} ({kind})" for name, kind in columns)
    return f"**{rows} {row_word}, {len(columns)} {column_word}**\n\nColumns: {listed}"
```
Every code not in `ERROR_MESSAGES` (`invalid_request`, `invalid_messages`, `not_found`, `method_not_allowed`,
`http_error`, `internal_error`, any unknown code), a missing or non-string code, a non-JSON or non-object body, and every
network error map to `MSG_GENERIC`. The UI never shows the backend `detail`, a stack trace or the key.

## Errors (`frontend/errors.py`)
```python
class FrontendError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class InvalidInputError(FrontendError):
    """A check before any request failed."""


class RequestFailedError(FrontendError):
    """The backend call failed or returned something unusable."""


class DatasetExpiredError(RequestFailedError):
    """The backend no longer holds the dataset (`dataset_not_found`)."""
```

## Models (`frontend/models.py`; frontend-owned, pydantic, never import the backend's)
```python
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
```
(`binascii.Error` is a `ValueError`, so invalid base64 becomes a pydantic `ValidationError`.)

## Client (`frontend/client.py`)
```python
DATASETS_PATH = "/api/v1/datasets"
KEY_HEADER = "X-Groq-Api-Key"


class BackendClient:
    def __init__(self, base_url: str, timeout: float, http: httpx.AsyncClient) -> None: ...
    async def upload_dataset(self, filename: str, content: bytes) -> DatasetInfo: ...
    async def get_dataset(self, dataset_id: str) -> DatasetInfo: ...  # see specs/restore-dataset/SPEC.md
    async def ask(self, dataset_id: str, messages: list[Message], api_key: str) -> Answer: ...
```
- URLs: `f"{base_url.rstrip('/')}{DATASETS_PATH}"` and
  `f"{base_url.rstrip('/')}{DATASETS_PATH}/{urllib.parse.quote(dataset_id, safe='')}/messages"`.
- Upload sends `files={"file": (filename, content, "text/csv")}`; ask sends `headers={KEY_HEADER: api_key}` and
  `json={"messages": messages}`. Both pass `timeout=self._timeout`. The key travels **only** in that header.
- `httpx.HTTPError`, `httpx.InvalidURL` or `UnicodeEncodeError` while sending → `RequestFailedError(MSG_GENERIC)`
  raised `from None` (the original text may quote the key).
- Non-2xx → `_error_for(response)`:
  - body code `dataset_not_found` → `DatasetExpiredError(MSG_DATASET_EXPIRED)`;
  - code `rate_limited` and a `Retry-After` header that is a whole number ≥ 1 (`str.isdigit()` and `int(...) >= 1`) →
    `RequestFailedError(MSG_RATE_LIMITED_WAIT.format(seconds=<n>))`; other or missing header → `MSG_RATE_LIMITED`;
  - otherwise `RequestFailedError(ERROR_MESSAGES.get(code, MSG_GENERIC))` (a non-string code counts as unknown).
- 2xx: body parsed with `DatasetInfo.model_validate` / `Answer.model_validate`; a non-JSON body or a
  `pydantic.ValidationError` → `RequestFailedError(MSG_GENERIC)` `from None`.
- Helper `_json_object(response) -> dict[str, Any]` (lab 8): `{}` for a non-JSON or non-object body.

## Handlers (`frontend/handlers.py`; UI-agnostic, raise `FrontendError`s)
```python
ARGS_MAX_CHARS = 500
ELLIPSIS = "…"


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


async def load_dataset(path: str | Path, client: BackendClient, max_bytes: int) -> LoadedDataset: ...
async def restore_dataset(dataset_id: str, client: BackendClient) -> LoadedDataset: ...  # specs/restore-dataset/SPEC.md
async def ask_question(
    question: str,
    api_key: str,
    dataset_id: str | None,
    conversation: list[Message],
    client: BackendClient,
    charts_dir: Path,
) -> AskResult: ...
def format_tool_title(step: ToolStep) -> str: ...
def format_tool_body(step: ToolStep) -> str: ...
def chart_file_stem(title: str) -> str: ...
def save_chart(chart: ChartImage, charts_dir: Path) -> Path: ...
```
**`load_dataset`**, in this order, no request until all checks pass:
1. `Path(path).suffix.lower() != ".csv"` → `InvalidInputError(MSG_NOT_CSV)`.
2. `Path(path).stat().st_size > max_bytes` → `InvalidInputError(MSG_FILE_TOO_LARGE)` (exactly `max_bytes` is allowed).
3. Read the bytes, `info = await client.upload_dataset(Path(path).name, content)`.
4. Return `LoadedDataset(info.dataset_id, dataset_summary(info.rows, [(c.name, c.kind) for c in info.columns]),
   [c.name for c in info.columns], rows)`, where each preview row becomes `[row.get(name) for name in headers]` with
   `None` replaced by `""`.

**`ask_question`**, checks in this order, each with **no request**:
1. `key = api_key.strip()`; empty → `InvalidInputError(MSG_ENTER_KEY)`.
2. Key not header-safe (`not (key.isascii() and key.isprintable() and " " not in key)`) → `InvalidInputError(MSG_CHECK_KEY)`.
3. `not dataset_id` → `InvalidInputError(MSG_NO_DATASET)`.
4. `text = question.strip()`; empty → `InvalidInputError(MSG_EMPTY_QUESTION)`.

Then `messages = [*conversation, {"role": "user", "content": text}]`, `answer = await client.ask(dataset_id, messages, key)`.
The **input lists are never modified**. Result:
- `conversation = [*messages, {"role": "assistant", "content": answer.answer}]` (text only, never steps or charts);
- `entries`, in this order: `ChatEntry("user", text)`; one `ChatEntry("assistant", format_tool_body(s),
  title=format_tool_title(s))` per step; `ChatEntry("assistant", answer.answer)`; one
  `ChatEntry("assistant", chart.title, image_path=str(save_chart(chart, charts_dir)))` per chart.
- Any `FrontendError` from the client propagates unchanged; nothing is saved for a failed question.

**`format_tool_title`**: `TOOL_ERROR_TITLE` if `step.is_error` else `TOOL_TITLE`, `.format(tool=step.tool)`.
**`format_tool_body`**: `args = json.dumps(step.args, ensure_ascii=False, sort_keys=True)`; if `len(args) > ARGS_MAX_CHARS`
→ `args[:ARGS_MAX_CHARS] + ELLIPSIS`; return `TOOL_BODY.format(args=args, summary=step.summary)`.
**Chart file names** (so downloads from different questions never share a name; `handlers.py`):
```python
CHART_NAME_FALLBACK = "chart"
CHART_NAME_MAX_CHARS = 40
CHART_SUFFIX_CHARS = 6


def chart_file_stem(title: str) -> str:
    """Lower-case words of the title joined by "_", cut to CHART_NAME_MAX_CHARS; CHART_NAME_FALLBACK if none."""
    words = re.findall(r"\w+", title.lower())
    stem = "_".join(words)[:CHART_NAME_MAX_CHARS].strip("_")
    return stem or CHART_NAME_FALLBACK
```
(`\w` is Unicode, so Cyrillic letters and digits are kept; punctuation, spaces and emoji become separators.)

**`save_chart`**: folder `charts_dir / uuid.uuid4().hex` (created with `parents=True`), file
`f"{chart_file_stem(chart.title)}_{folder.name[:CHART_SUFFIX_CHARS]}.png"` (e.g. `orders_per_city_3f2a9c.png`) with the
PNG bytes; returns the file path. A new folder per chart, so ids that restart at 1 on every question never collide.

## UI (`frontend/ui.py`)
```python
CHAT_HEIGHT = 520
CHAT_BUTTONS = ["copy", "copy_all"]
CHAT_ELEM_ID = "chat"
HIDDEN_CHAT_BUTTONS = ("Share", "Clear")  # aria-labels of Gradio's own chat buttons we hide (see SPEC)
DOWNLOAD_DIVIDER = f"#{CHAT_ELEM_ID} a.download-link::after"  # the divider Gradio draws right of the download link
CHART_TITLE = f"#{CHAT_ELEM_ID} label[data-testid='block-label']"  # the title Gradio floats over a chart image
PAGE_CSS = (
    ", ".join([*(f"#{CHAT_ELEM_ID} button[aria-label='{label}']" for label in HIDDEN_CHAT_BUTTONS), DOWNLOAD_DIVIDER])
    + " { display: none !important; } "
    + f"{CHART_TITLE} {{ position: static !important; margin-bottom: var(--size-2); }}"
)
DELETE_CACHE = (3600, 3600)  # Gradio cache cleanup: every hour, files older than an hour


def render_chat(entries: list[ChatEntry]) -> list[gr.ChatMessage]: ...
async def load_for_ui(path: str, client: BackendClient, max_bytes: int) -> tuple[Any, ...]: ...
async def restore_for_ui(dataset_id: str | None, client: BackendClient) -> tuple[Any, ...]: ...  # restore-dataset SPEC
async def ask_for_ui(
    question: str, api_key: str, dataset_id: str | None, conversation: list[Message], chat: list[ChatEntry],
    client: BackendClient, charts_dir: Path,
) -> tuple[Any, ...]: ...
def no_change(count: int) -> tuple[dict[str, Any], ...]: ...
def clear_chat() -> tuple[list[Message], list[ChatEntry], list[gr.ChatMessage]]: ...
def reset_dataset() -> tuple[Any, ...]: ...
def build_ui(client: BackendClient, settings: FrontendSettings, charts_dir: Path) -> gr.Blocks: ...
```
`ask_question` and `ask_for_ui` take more arguments than ruff's default limit: put `# noqa: PLR0913, PLR0917` on the
`def` line, exactly as `backend/api/routes.py` does for `ask_question`. Those and the `TRY004` one in `models.py` are the
only planned `noqa`s; for any other ruff finding change the code, and if that is not possible, stop and report.
**`render_chat`**: entry with `title` → `gr.ChatMessage(role, content=text, metadata={"title": title, "status": "done"})`;
with `image_path` → `gr.ChatMessage(role, content=gr.Image(value=image_path, label=text, buttons=["download", "fullscreen"]))`;
else `gr.ChatMessage(role, content=text)`.

**`load_for_ui`** → outputs `[dataset_state, conversation_state, chat_state, chatbot, summary_md, preview_df]`:
success → `(dataset_id, [], [], [], gr.update(value=summary, visible=True),
gr.update(value={"headers": headers, "data": rows}, visible=True))`; `FrontendError` →
`gr.Warning(message, title=texts.ERROR_TITLE)` and return `no_change(6)` (nothing changes, so the previous dataset stays;
no error box, see "Verified Gradio facts").

`no_change(count: int) -> tuple[dict[str, Any], ...]` (in `ui.py`) returns `count` times `gr.update()`.

**`ask_for_ui`** → outputs `[question_box, dataset_state, conversation_state, chat_state, chatbot, summary_md, preview_df]`:
- success → `("", dataset_id, result.conversation, new_chat, render_chat(new_chat), gr.update(), gr.update())` with
  `new_chat = [*chat, *result.entries]`;
- `DatasetExpiredError` → `gr.Warning(message)` and return the reset values: `(question, None, [], [], [],
  gr.update(value="", visible=False), gr.update(value=None, visible=False))` (the question stays so it can be re-sent);
- any other `FrontendError` → `gr.Warning(message, title=texts.ERROR_TITLE)` and return `no_change(7)` (chat,
  conversation and question stay as they were; the event ends normally, so `.then` unlocks Send and no error box shows).
- The page callbacks never raise `gr.Error`. The `.failure` unlock stays for unexpected exceptions.

**`clear_chat`** → `([], [], [])` for `[conversation_state, chat_state, chatbot]` (dataset and key stay).
**`reset_dataset`** (file field cleared by the user) → `(None, [], [], [], gr.update(value="", visible=False),
gr.update(value=None, visible=False))` for `[dataset_state, conversation_state, chat_state, chatbot, summary_md, preview_df]`.

**Events** (`build_ui`; every callback is a closure that calls the module function with `client`, settings or `charts_dir`, except
`restore_dataset`, which is a `functools.partial`, see `specs/restore-dataset/SPEC.md`):
| Trigger | Function | api_name | Notes |
|---|---|---|---|
| `file.upload` | `load_for_ui(path, ...)` | `load_dataset` | |
| `sample_button.click` | `load_for_ui(str(SAMPLE_CSV), ...)` | `load_sample` | the file field is not touched |
| `file.clear` | `reset_dataset` | `reset_dataset` | |
| `demo.load` | `restore_for_ui(dataset_id, ...)` | `restore_dataset` | `show_progress="hidden"`, `concurrency_limit=None`; see `specs/restore-dataset/SPEC.md` |
| `gr.on([send.click, question_box.submit])` | lock: `gr.update(interactive=False)` → `send` | — | `api_visibility="private"`, `queue=False` |
| `.then(...)` | `ask_for_ui` | `ask` | `concurrency_limit=None` (users never wait for each other) |
| `.then(...)` on `ask` | unlock: `gr.update(interactive=True)` → `send` | — | `api_visibility="private"`; runs after a success |
| `.failure(...)` on `ask` | the same unlock function → `send` | — | `api_visibility="private"`; runs after an unexpected exception |
| `clear_button.click` | `clear_chat` | `clear_chat` | |

Blocks: `gr.Blocks(title=texts.PAGE_TITLE, analytics_enabled=False, delete_cache=DELETE_CACHE)`. While `ask` runs,
Gradio's own progress indicator shows on its outputs (the chatbot); nothing extra is built for a "working" state.

## Configuration (`frontend/config.py`, `ANALYST_` prefix, `.env` file, `extra="ignore"`, frozen)
| Setting | Type | Default | Meaning |
|---|---|---|---|
| `BACKEND_URL` | `str \| None`, validated by `require_http_url` | `None` | unset = call the API in the same process |
| `REQUEST_TIMEOUT_S` | `float`, `gt=0` | `55` | one backend call; must stay above the backend `AGENT_TIMEOUT_S` (45) |
| `MAX_UPLOAD_BYTES` | `int`, `gt=0` | `5_000_000` | **the same variable as the backend setting**, so the two limits never differ |

`get_frontend_settings()` is `@lru_cache`d, like the backend's `get_settings()`.
`charts_dir() -> Path` (in `config.py`): `Path(tempfile.gettempdir()) / "llm_data_analyst_charts"`.
`.env.example` gets a frontend block (exact lines):
```
# Frontend: leave BACKEND_URL unset to call the API in the same process (any port works).
# Set it only to use an API running elsewhere.
# ANALYST_BACKEND_URL=http://127.0.0.1:8000
# Seconds the page waits for one backend call (keep it above ANALYST_AGENT_TIMEOUT_S)
# ANALYST_REQUEST_TIMEOUT_S=55
```
`ANALYST_MAX_UPLOAD_BYTES` is already listed (backend block) and is not repeated.

**Shared URL check** (`src/llm_data_analyst/settings_utils.py`, new; outside `backend/` so both sides may import it):
```python
def require_http_url(value: str) -> str:
    """The URL must be http(s) with a host; the string is returned unchanged."""
```
It holds the check that is today inside `backend/config.py` `_check_base_url` (`urlparse`, scheme in `{"http", "https"}`,
a hostname, message `"must be an http(s) URL with a host"`). `_check_base_url` then just returns
`require_http_url(value)`; the backend behaviour and its tests stay the same. The frontend uses
`Annotated[str, AfterValidator(require_http_url)] | None = None`.

## Sample dataset (`frontend/assets/sample_sales.csv`)
`frontend/assets/__init__.py` holds only `SAMPLE_CSV = Path(__file__).parent / "sample_sales.csv"` (and a one-line
docstring); `ui.py` and the tests import it from there.
Fully synthetic (no real people), UTF-8, comma-separated, generated once by the seeded script in plan session S1
(about 13 KB). 200 rows, columns and expected kinds after the backend loader:
`order_id` number, `date` date (all 12 months of 2025), `city` text (6 Ukrainian city names in Cyrillic), `category` text,
`product` text, `quantity` number (one outlier: order 137 has 250, all others 1–10), `unit_price` number, `discount`
number (8 empty cells), `payment` text (`card`/`cash`/`online`), `returned` boolean (`true`/`false`, 20 true).
These properties are asserted by tests, so a later edit cannot silently break the example questions. Hatch packages
everything under `src/llm_data_analyst`, so the CSV is in the wheel and the Docker image.

## `main.py` (`src/llm_data_analyst/main.py`)
Same structure as lab 8's `main.py` (copy, adapt names):
```python
IN_PROCESS_BACKEND_URL = "http://in-process"  # placeholder host; the ASGI transport ignores it


def _close_on_shutdown(app: FastAPI, http: httpx.AsyncClient) -> None: ...  # wraps app.router.lifespan_context
def create_app() -> FastAPI: ...
app = create_app()
```
`create_app()`: `settings = get_frontend_settings()`, `api = create_api()`; if `settings.backend_url is None`:
`http = httpx.AsyncClient(transport=httpx.ASGITransport(app=api))` and the URL `IN_PROCESS_BACKEND_URL`; else
`http = httpx.AsyncClient()` and `settings.backend_url`. `_close_on_shutdown(api, http)`;
`client = BackendClient(url, settings.request_timeout_s, http)`;
return `gr.mount_gradio_app(api, build_ui(client, settings, charts_dir()), path="/", css=PAGE_CSS)` (`PAGE_CSS` imported
from `frontend/ui.py`).
The in-process calls work at run time because uvicorn runs the lifespan of `api` (the outer app), which fills
`api.state`. Local run: `uv run uvicorn llm_data_analyst.main:app --port 8000`.

**English-only page.** All page text is English, Gradio's built-in texts included (see "Verified Gradio facts" → UI
language). `main.py` adds, before mounting the UI, `api.add_middleware(EnglishPageMiddleware)`:
```python
PAGE_PATH = "/"
HEAD_TAG = "<head>"
ENGLISH_LOCALE_SCRIPT = (
    "<script>"
    "Object.defineProperty(navigator, 'language', {get: () => 'en'});"
    "Object.defineProperty(navigator, 'languages', {get: () => ['en']});"
    "</script>"
)


def force_english(html: str) -> str:
    """Inserts ENGLISH_LOCALE_SCRIPT right after the first HEAD_TAG; unchanged if there is none."""


class EnglishPageMiddleware:
    """Pure ASGI middleware: adds ENGLISH_LOCALE_SCRIPT to the page HTML. See specs/frontend/SPEC.md."""

    def __init__(self, app: ASGIApp) -> None: ...
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None: ...
```
- A **pure ASGI** middleware (`starlette.types`), not `BaseHTTPMiddleware`/`@app.middleware("http")`, so the Gradio queue
  and streaming routes pass through untouched.
- It changes a response only when all hold: `scope["type"] == "http"`, method `GET`, `scope["path"] == PAGE_PATH`, status
  200, `content-type` starts with `text/html`, and no `content-encoding` header. Every other request and response is passed
  on unchanged (same messages, same order).
- For the page: it holds back `http.response.start`, collects the body (`more_body`), decodes it as UTF-8, applies
  `force_english`, sets `content-length` to the new byte length (other headers kept), then sends the start message and one
  body message.
- The UI never offers another language.

## Non-functional
- Python 3.13, typed, ruff and mypy (strict) clean, complexity ≤ 5; no real Groq call in any test.
- Different users never wait for each other (`concurrency_limit=None` on `ask`).
- A page reload keeps the dataset id (browser storage) and loses the chat (per-session state); the description says so.
  Details in `specs/restore-dataset/SPEC.md`.
- Chart files: the originals stay under `charts_dir()` (a few tens of KB each; the free Render disk is wiped on every
  restart or sleep); Gradio's copies are cleaned by `delete_cache`. Accepted, no pruning code.

## Out of scope
Streaming, showing the question before the answer arrives, editing or retrying a message, a charts panel (only as the
S5 fallback), keeping the chat or the key across reloads (only the dataset id is kept), authentication, a pre-check of the question length (the backend checks it
before any Groq call), translations of the UI.

## Test cases (write each first, see it fail)
Unit tests mirror `src/` (`tests/unit/frontend/<module>_test.py`, `tests/unit/main_test.py`,
`tests/unit/settings_utils_test.py`).
- **settings_utils**: http and https with a host pass and are returned unchanged; `ftp://x`, `http://`, `localhost:8000`,
  `""` raise `ValueError` with the message. The backend config tests keep passing unchanged.
- **texts**: `KEY_URL == "https://console.groq.com/keys"` and `KEY_INFO` is the Markdown link
  `"Don't have one? [Get a free key](https://console.groq.com/keys)."` (built from `KEY_URL`); `upload_label` for 5_000_000 → `"CSV file (up to 5 MB)"`, 1_500_000 → `"... 1.5 MB)"`; `dataset_summary`
  singular/plural for rows and columns, the column list order and format; `ERROR_MESSAGES` keys are exactly the ten codes
  of the table; every example question is non-empty and at least one has Cyrillic letters.
- **config**: defaults; env overrides (`ANALYST_BACKEND_URL`, `ANALYST_REQUEST_TIMEOUT_S`, `ANALYST_MAX_UPLOAD_BYTES`);
  rejections (bad URL, `0`, negative); `max_upload_bytes` default equals the backend `Settings` default; the
  `.env.example` lines above are present; `get_frontend_settings` is cached; `charts_dir()` is under the system temp dir.
- **models**: valid bodies parse; `png` is the decoded bytes; invalid base64, a non-string `png_base64`, missing fields
  → `ValidationError`; extra fields ignored.
- **client** (`httpx.MockTransport`): upload is multipart with field `file`, the file name and bytes; ask sends the key
  header, the JSON body and the quoted dataset id in the URL; base URL with a trailing slash; both parse success; every row
  of `ERROR_MESSAGES` (one parametrized test); unknown code, non-string code, non-JSON and non-object bodies → generic;
  `dataset_not_found` → `DatasetExpiredError`; `rate_limited` with `Retry-After: 7` → the wait message with 7; with `0`,
  `abc`, `1.5` or no header → `MSG_RATE_LIMITED`; a 200 with a malformed body → generic; transport error, timeout,
  `InvalidURL` and a non-ASCII key (`UnicodeEncodeError`) → generic and the key is not in the message, `str(error)` or
  `__cause__`/`__context__` text (`from None`); the timeout is passed on.
- **handlers**: every pre-check of both use cases, with an autospec mock of `BackendClient` (assert it was not called);
  `.CSV` upper case accepted; size exactly `max_bytes` accepted and `+1` rejected; load success (summary, headers,
  `None` → `""`, missing key in a preview row → `""`); ask success (entries in order, titles/bodies, the conversation grew by
  exactly question + answer, inputs not modified, question and key stripped before use); a client error leaves the given
  lists unchanged and saves no chart; `format_tool_body` with long args (cut at 500 + `…`), Unicode kept, sorted keys,
  empty args `{}`; `save_chart` writes a valid PNG (`tests/shared/png.py`), name `<chart_file_stem(title)>_<first 6 chars
  of its folder name>.png`, two charts with the same id and title land in different folders with different names;
  `chart_file_stem`: `"Orders per city"` → `orders_per_city`, Cyrillic kept (`"Кількість по містах (2025)"` →
  `кількість_по_містах_2025`), punctuation and emoji dropped (`"📊 Sales!!"` → `sales`), cut at 40 chars with no
  trailing `_`, `""` and a title of only symbols or spaces → `chart`.
- **ui** (build only; callbacks called directly): title, analytics off, `delete_cache`; components and labels exist (key
  is a password field, file field accepts `.csv`, dataset info hidden at start); examples equal `texts.EXAMPLE_QUESTIONS`;
  the chatbot has `buttons == CHAT_BUTTONS` (no "share") and `elem_id == CHAT_ELEM_ID`; `PAGE_CSS` equals
  `"#chat button[aria-label='Share'], #chat button[aria-label='Clear'], #chat a.download-link::after { display: none
  !important; } #chat label[data-testid='block-label'] { position: static !important; margin-bottom: var(--size-2); }"`
  written on one line, with a single space where this line wraps (the literal is the thing asserted);
  `render_chat` for the three entry kinds (metadata `status` `done`; image with the download button); `load_for_ui`
  success values, and on failure a `UserWarning` with the message plus `no_change(6)` (no exception); `ask_for_ui` success
  (question cleared, chat appended), on failure (a pre-check and a client error) a `UserWarning` with the message plus
  `no_change(7)` (no exception), `no_change(n)` is `n` times `gr.update()`,
  expired → `UserWarning` plus reset values; `clear_chat` and `reset_dataset` values; the event table: api names, the
  sample callback loads `SAMPLE_CSV`, lock → ask → unlock order; after `ask` there are exactly two unlock steps, one
  `.then` (neither `trigger_only_on_success` nor `trigger_only_on_failure`) and one `.failure`
  (`trigger_only_on_failure=True`), both setting `send` to `interactive=True`; lock and both unlocks private; `ask` has
  `concurrency_limit=None`; `ask` is triggered by both the button and Enter.
- **sample CSV** (`tests/unit/frontend/assets/sample_sales_test.py`, reads the file with the standard `csv` module): exists, ≤ 30 KB, UTF-8, the 10 column names in
  order, 200 rows, Cyrillic city names, the `quantity` outlier (order 137 = 250, all others ≤ 10), 8 empty `discount` cells,
  `returned` only `true`/`false`, 12 distinct months.
- **main** (unit, lab 8 style): mounts the UI at `/` on the API app; in-process transport when `BACKEND_URL` is unset;
  network client otherwise; `build_ui` gets the client, the settings and `charts_dir()`; the in-process client reaches
  `/api/health`; the HTTP client stays open while the app runs and is closed on shutdown; `main.app` is a FastAPI app.
  English page: `force_english` puts the script right after the first `<head>` (once, a second `<head>` untouched) and
  returns other HTML unchanged; `EnglishPageMiddleware` around a tiny Starlette/FastAPI app: the HTML at `/` gets the
  script and a matching `content-length`, and a body sent in several chunks is handled; unchanged: another path, a non-GET
  method, a non-200 status, a non-HTML type, a `content-encoding` response, a non-http scope (lifespan); `create_app`
  adds the middleware. `create_app` mounts the UI with `css=PAGE_CSS`.
- **Integration (pairs)**, under `tests/integration/`:
  - `frontend_client_backend_api_test.py`: real `BackendClient` → real `create_api()` app in-process (lifespan entered),
    `fake_groq` behind the real `GroqClient`: upload the sample CSV (expected kinds per column, `rows == 200`); ask with a
    scripted tool call (`aggregate`) then a chart call (`make_chart`) then an answer → steps, a decoded PNG chart and the
    answer come back; the key reaches Groq only in `Authorization`; Groq 401 → `MSG_CHECK_KEY`; Groq 429 without
    `Retry-After` → `MSG_RATE_LIMITED`; an unknown dataset id → `DatasetExpiredError`; a backend pre-check
    (`message_too_long`) never reaches Groq.
  - `frontend_handlers_client_test.py`: `load_dataset` and `ask_question` with the real client against a
    `httpx.MockTransport` that serves backend-shaped bodies built from the backend schemas (factories): load the sample,
    ask, a chart file appears on disk.
  - `frontend_ui_handlers_test.py`: `load_for_ui` and `ask_for_ui` with the real handlers and client (MockTransport):
    success values, a backend error → a `UserWarning` with the mapped text and the no-change values, expired → reset values.
  - `main_app_test.py`: `with TestClient(create_app())`: `GET /api/health` is 200, `GET /` serves the page with the title
    and with `ENGLISH_LOCALE_SCRIPT` placed before the first `<script type="module"`, `GET /config` returns
    `"css" == PAGE_CSS`,
    an upload through the combined app works (the lifespan filled the store).
  Integration coverage ≥ 95%, unit 100%, combined 100% (CI gates; never lower them).

## Acceptance criteria
1. Every row of the error mapping and every pre-check is covered by a unit test; pre-checks assert no request.
2. A chart returned by the agent shows in the chat as an image whose file is named after its title plus a short unique
   part (`<stem>_<6 chars>.png`); charts of different questions never share a download name. Neither the chat nor a chart
   message shows a "share" button, and the chat has no own "Clear" button (only the page's "Clear chat").
3. In a real browser, checked by the student locally: load the sample, ask the example questions (one bar chart split by
   payment, one line chart), see the collapsed tool calls and the answers, download a chart PNG. If the chat image has no
   download button, run plan session S5.
4. CI green with the existing coverage gates; pre-commit green.
