# Restore-dataset spec: the page remembers its dataset across a reload

## Purpose
Today the dataset id lives in a per-tab `gr.State`, which Gradio clears on every reload. The dataset stays in the
backend's memory (until its idle time runs out or it is evicted), but the page forgets its id, so the user must upload
the file again, and the old copy takes a store slot for nothing.
After this change the page keeps the **dataset id** in the browser (`gr.BrowserState`, encrypted `localStorage`). When the
page opens, it asks the backend for that dataset and, if the backend still holds it, shows its summary and preview again.

This SPEC is the source of truth for the feature. Names, texts and values in code blocks and tables are exact: copy them.
`specs/frontend/SPEC.md` and `specs/agent-api/SPEC.md` are already updated to match it.

## Decisions (made with the student, 2026-12-02; do not revisit)
| # | Question | Decision |
|---|---|---|
| 1 | What comes back after a reload? | **Only the dataset** (summary and preview). The chat and the conversation start empty. |
| 2 | Is the Groq key kept? | **No.** The key is never stored; the user pastes it again. |
| 3 | The saved dataset is gone when the page opens | Show the **same toast as today**: `texts.MSG_DATASET_EXPIRED`, and forget the saved id. |
| 4 | Does opening the page count as "use"? | **Yes.** Restoring reads the dataset through `DatasetStore.get`, which resets its idle time. |
| 5 | How does the page get the dataset info? | A new endpoint **`GET /api/v1/datasets/{dataset_id}`** that returns the upload's body shape. |
| 6 | Two tabs | One saved id per browser: the last dataset loaded in any tab is the one a reload brings back. Accepted. |
| 7 | Scope | This change only. **One process, one worker, no SQLite, no new setting.** |

## Verified Gradio facts (Gradio 6.32.0; checked in the installed source and by a spike on 2026-12-02; do not re-derive)
- `gr.BrowserState(default_value=None, *, storage_key=None, secret=None)`. Without `storage_key`/`secret`, each is a random
  16-char string made when the component is built, i.e. once per process.
- In the browser, on mount, the component reads `localStorage[storage_key]`, decrypts it with `secret` (AES) and
  `JSON.parse`s it. A missing entry or any decrypt/parse failure gives `default_value`. When an event sets a new value, the
  browser encrypts it and writes it to `localStorage[storage_key]`.
- Python side: `preprocess(None)` returns `default_value`; any other value passes through unchanged. `postprocess` passes
  the value through (pydantic models become dicts).
- `gr.update()` returned for a `BrowserState` output postprocesses to `{"__type__": "update"}` (no `value`), so the stored
  value stays as it was (spike). `None` is stored as JSON `null` and reads back as `default_value` (`None`).
- `BrowserState` is **not** a subclass of `gr.State`.
- Gradio's own code reads a `BrowserState` in a page-load event (`ChatInterface` uses `on(triggers=[self.load, ...],
  inputs=[saved_conversations])`; `external.py` uses `gr.on(demo.load, inputs=[browser_state])`). This is the supported way.
- `demo.load(fn, inputs=..., outputs=..., api_name="restore_dataset", show_progress="hidden", concurrency_limit=None)`
  registers a `BlockFunction` with `targets == [(demo._id, "load")]`, `show_progress == "hidden"`,
  `concurrency_limit is None`, `api_visibility == "public"` (spike).
- With `functools.partial(restore_for_ui, client=client)` as the load function, Gradio sees it as async
  (`inspect.iscoroutinefunction` is `True`), the API lists only `dataset_id`, and `process_api` runs it (spike, 2026-12-02).
- The secret is random per process, so after a restart (Render sleep, redeploy) the saved value cannot be decrypted and
  reads back as `None`. That is wanted: the backend's memory is gone after a restart too, so there is nothing to restore.
  We do **not** set `secret`.
- We **do** set a fixed `storage_key` (`DATASET_STORAGE_KEY`), so every restart overwrites the same `localStorage` entry
  instead of leaving a new random one behind each time.
- Not checkable without a browser (the student checks them, Acceptance 3): that the load event sees the stored id after a
  reload, and that a `gr.Warning` raised in the load event shows as a toast.

## Backend: `GET /api/v1/datasets/{dataset_id}` (`backend/api/routes.py`)
- No key needed (like the upload). The id is a 128-bit random token; knowing it is the only access check, as for
  `/messages`.
- `200`: the **same body shape as the upload** (`DatasetResponse`: `dataset_id`, `rows`, `columns`, `preview`), built from
  the stored frame with `describe_dataset`.
- Unknown or expired id → `404 dataset_not_found` (the existing `DatasetNotFoundError` from `DatasetStore.get`; no new
  error code, no new error class).
- The lookup goes through `DatasetStore.get`, so the dataset's idle time is reset and it moves to the "recently used" end
  (no change to `DatasetStore`).
- Code (exact names):
```python
_DATASET_ERRORS: dict[int | str, dict[str, Any]] = {404: {"model": ErrorResponse}}


@router.get("/api/v1/datasets/{dataset_id}", responses=_DATASET_ERRORS)
async def get_dataset(
    dataset_id: str,
    store: Annotated[DatasetStore, Depends(get_store)],
) -> DatasetResponse:
    return _dataset_response(dataset_id, store.get(dataset_id))


def _dataset_response(dataset_id: str, df: pd.DataFrame) -> DatasetResponse:
    info = describe_dataset(df)
    return DatasetResponse(
        dataset_id=dataset_id,
        rows=info.rows,
        columns=[ColumnOut(name=c.name, kind=c.kind) for c in info.columns],
        preview=info.preview,
    )
```
  `upload_dataset` keeps its read and `load_csv` lines and ends with `return _dataset_response(store.add(df), df)` (the
  shared helper replaces its own `DatasetResponse(...)` block; its behaviour does not change). `import pandas as pd` is
  added to `routes.py` for the type. Put `get_dataset` right after `upload_dataset` and `_dataset_response` right after
  `_answer_response` (the private helpers stay at the end of the file).
- Other methods on the new path (`POST`, `DELETE`, ...) give the app's existing `405 method_not_allowed`. `GET` on
  `/api/v1/datasets` (no id) stays `405` (existing test).

## Frontend client (`frontend/client.py`)
```python
class BackendClient:
    async def upload_dataset(self, filename: str, content: bytes) -> DatasetInfo: ...  # unchanged behaviour
    async def get_dataset(self, dataset_id: str) -> DatasetInfo: ...                   # new
    async def ask(self, dataset_id: str, messages: list[Message], api_key: str) -> Answer: ...  # unchanged behaviour
    def _dataset_url(self, dataset_id: str) -> str: ...                                # new helper
    async def _send(self, method: str, url: str, *, headers=..., json=..., files=...) -> httpx.Response: ...
```
- `_dataset_url(dataset_id)` returns `f"{self._datasets_url}/{urllib.parse.quote(dataset_id, safe='')}"`. `ask` uses
  `f"{self._dataset_url(dataset_id)}/messages"` (same URL as today).
- `_send` gets a first positional parameter `method: str` and calls
  `self._http.request(method, url, headers=headers, json=json, files=files, timeout=self._timeout)` instead of
  `self._http.post(...)`. Everything else in `_send` (the caught exceptions, `from None`, `_error_for`) stays.
  `upload_dataset` and `ask` pass `"POST"`.
- `get_dataset(dataset_id)`: `response = await self._send("GET", self._dataset_url(dataset_id))`, then
  `return _parse(DatasetInfo, response)`. No key header, no body, the same timeout.
- Errors are the existing mapping: `dataset_not_found` → `DatasetExpiredError(MSG_DATASET_EXPIRED)`; anything else → the
  usual `RequestFailedError` texts; network errors and malformed bodies → `MSG_GENERIC`.

## Frontend handlers (`frontend/handlers.py`)
```python
async def restore_dataset(dataset_id: str, client: BackendClient) -> LoadedDataset: ...  # new
def _loaded(info: DatasetInfo) -> LoadedDataset: ...                                       # new helper
```
- `_loaded(info)` holds the last two lines of today's `load_dataset` (the summary and
  `LoadedDataset(info.dataset_id, summary, [c.name for c in info.columns], _preview_rows(info))`).
  `load_dataset` ends with `return _loaded(await client.upload_dataset(file.name, content))`; its behaviour does not change.
- `restore_dataset(dataset_id, client)`: `return _loaded(await client.get_dataset(dataset_id))`. No checks of its own (the
  UI never calls it with an empty id). Every `FrontendError` from the client propagates unchanged.

## Texts (`frontend/texts.py`)
Only `DESCRIPTION` changes (the last sentence). New value, exact:
```python
DESCRIPTION = (
    "Upload a CSV file and ask questions about it in plain language, in any language. "
    "The agent answers by calling fixed analysis tools on your table and can draw charts; it never runs code. "
    "Your Groq API key is sent with each question and is never stored. "
    "Reloading the page brings your dataset back while the server still holds it, but starts a new chat."
)
```
No new text constant: the expired toast is the existing `MSG_DATASET_EXPIRED`, other failures use the existing mapped
texts with `ERROR_TITLE`.

## UI (`frontend/ui.py`)
New constant and function (exact):
```python
DATASET_STORAGE_KEY = "llm_data_analyst_dataset_id"  # the browser storage entry that keeps the dataset id


async def restore_for_ui(dataset_id: str | None, client: BackendClient) -> tuple[Any, ...]: ...
def _dataset_values(loaded: LoadedDataset) -> tuple[Any, ...]: ...  # new helper
```
- `_dataset_values(loaded)` returns the success tuple that `load_for_ui` returns today:
  `(loaded.dataset_id, [], [], [], gr.update(value=loaded.summary, visible=True),
  gr.update(value={"headers": loaded.preview_headers, "data": loaded.preview_rows}, visible=True))`.
  `load_for_ui` returns `_dataset_values(loaded)` on success (behaviour unchanged). Import `LoadedDataset` and
  `restore_dataset` from `handlers`.
- `restore_for_ui(dataset_id, client)` → outputs `[dataset_state, conversation_state, chat_state, chatbot, summary_md,
  preview_df]` (the existing `loaded_outputs`), in this order of cases:
  1. `not dataset_id` (`None` or `""`) → return `no_change(6)`. **No request.** No toast.
  2. `loaded = await restore_dataset(dataset_id, client)` succeeds → return `_dataset_values(loaded)`.
  3. `DatasetExpiredError` → `gr.Warning(error.message)` (no title, as in `ask_for_ui`) and return `reset_dataset()`.
  4. any other `FrontendError` → `gr.Warning(error.message, title=texts.ERROR_TITLE)` and return `reset_dataset()`.
  It never raises for an expected problem (see the frontend SPEC "Error box"). In cases 3 and 4 the saved id is set to
  `None`, so the next reload does not try again.
- In `build_ui`:
  - `dataset_state = gr.BrowserState(None, storage_key=DATASET_STORAGE_KEY)` replaces `dataset_state = gr.State(None)`.
    Same variable name, same place, still the first item of `loaded_outputs`. `conversation_state` and `chat_state` stay
    `gr.State`. Do not pass `secret`.
  - No new closure: one more would push `build_ui` over the complexity limit (ruff C901). The event takes
    `functools.partial(restore_for_ui, client=client)` as its function; add `import functools` to `ui.py`.
  - A new event, registered right after the `file_field.clear(...)` line:
    `demo.load(functools.partial(restore_for_ui, client=client), inputs=dataset_state, outputs=loaded_outputs,
    api_name="restore_dataset", show_progress="hidden", concurrency_limit=None)`.
    `show_progress="hidden"`: it runs on every page open and is quick, so no loading overlay flashes over the page.
    `concurrency_limit=None`: page opens of different users never wait for each other.
  - Nothing else in `build_ui` changes (the other events keep their inputs and outputs; they now read and write the
    `BrowserState`).

Event table rows added to the frontend SPEC:
| Trigger | Function | api_name | Notes |
|---|---|---|---|
| `demo.load` (page open, also after a reload) | `restore_for_ui(dataset_id, ...)` | `restore_dataset` | `show_progress="hidden"`, `concurrency_limit=None` |

## Docs
- `README.md`, "Web page": replace the sentence `Reloading the page clears the dataset and the chat.` with
  `Reloading the page brings the dataset back while the server still holds it (30 minutes after its last use by default,
  see ANALYST_DATASET_TTL_S) and starts a new chat; paste the key again.` Keep every other sentence. No line over 120
  characters.
- `README.md`, "Agent and HTTP API" → the `Endpoints` code block: after the upload lines, add
  ```
  # read a stored dataset again (same reply as the upload); 404 dataset_not_found once it has expired
  curl http://127.0.0.1:8000/api/v1/datasets/<dataset_id>
  ```
- `.env.example`: no change (no new setting).

## Non-functional
- Python 3.13, typed, ruff and mypy (strict) clean, complexity ≤ 5. No new dependency, no new setting.
- Only the id is stored in the browser: never the key, the chat, the conversation or any data from the table.
- `src/llm_data_analyst/frontend/` still never imports `llm_data_analyst.backend`.
- One process, one worker; the store stays in memory (README "Free-tier notes" stays true).

## Out of scope
Keeping the chat or charts across a reload; remembering the key; several datasets per browser; a tab-separate id;
multiple workers or instances; a shared store (SQLite, Redis); a "forget my dataset" button (clearing the file field
already forgets it).

## Test cases (write each first, see it fail)
Unit tests mirror `src/`; integration tests are pairs. Reuse the existing fixtures and factories (`backend`,
`client`, `transport`, `DatasetInfoFactory`, `DatasetResponseFactory`, `ErrorResponseFactory`, `make_client`,
`backend_client`, `combined_app_client`). Data from factories; literals only when the literal is what is asserted.
- **routes** (`tests/unit/backend/api/routes_test.py`, existing `client`, `store`, `dataset_id` fixtures):
  - `GET /api/v1/datasets/{id}` of a stored frame → 200; body `dataset_id` is the id, `rows`, `columns` and `preview` are
    those of `describe_dataset` of the stored frame.
  - upload, then GET of the returned id → the GET body equals the upload body (the two routes share the shape).
  - needs no key (no `X-Groq-Api-Key` header → still 200).
  - unknown id → 404, `code == "dataset_not_found"`.
  - the lookup goes through the store: `mocker.spy(store, "get")` was called once with the id (the idle-time reset itself
    is already tested in `store_test.py`).
  - `DELETE` on the new path → 405 `method_not_allowed`.
- **client** (`tests/unit/frontend/client_test.py`, `RecordingTransport`):
  - `get_dataset("a/b c")` sends `GET`, `raw_path == b"/api/v1/datasets/a%2Fb%20c"`, empty body, no `X-Groq-Api-Key`
    header; the timeout is passed on.
  - a 200 body from `DatasetResponseFactory.build()` parses to a `DatasetInfo` with that id and rows.
  - 404 `dataset_not_found` → `DatasetExpiredError` with `MSG_DATASET_EXPIRED`.
  - another error code (e.g. `internal_error`) → `RequestFailedError(MSG_GENERIC)`, not a `DatasetExpiredError`.
  - a 200 with a malformed body → `MSG_GENERIC`; a network error (`httpx.ConnectError`) → `MSG_GENERIC`.
  - new test: `ask` and `upload_dataset` still send `POST` (one test, both calls).
- **handlers** (`tests/unit/frontend/handlers_test.py`, `backend` autospec mock):
  - `restore_dataset` awaits `backend.get_dataset` once with the id and returns the same `LoadedDataset` that
    `load_dataset` would build from that `DatasetInfo` (summary, headers, rows with `None` → `""`).
  - `DatasetExpiredError` and `RequestFailedError` from `get_dataset` propagate unchanged (same object).
  - The `backend` fixture in `tests/unit/frontend/conftest.py` gets
    `mock.get_dataset.return_value = DatasetInfoFactory.build()` (one line, next to the others).
- **ui** (`tests/unit/frontend/ui_test.py`):
  - `DATASET_STORAGE_KEY == "llm_data_analyst_dataset_id"`.
  - the page has exactly one `gr.BrowserState`; its `storage_key == DATASET_STORAGE_KEY` and `default_value is None`.
  - the `BrowserState` is the first output of `load_dataset`, `load_sample`, `reset_dataset` and `restore_dataset`, the
    third input and second output of `ask` (compare `_id`s).
  - `restore_for_ui(None, ...)` and `restore_for_ui("", ...)` → `no_change(6)`, `get_dataset` not awaited, no warning
    (use `warnings.catch_warnings()` + `warnings.simplefilter("error")` around the call).
  - success → equals what `load_for_ui` returns for the same `DatasetInfo` (build both from one factory object; call
    `load_for_ui` with the `csv_file` fixture), and `get_dataset` was awaited with the id.
  - `DatasetExpiredError` → `pytest.warns(UserWarning, match=re.escape(texts.MSG_DATASET_EXPIRED))`, values
    `== reset_dataset()`.
  - `RequestFailedError(texts.MSG_GENERIC)` → `pytest.warns(UserWarning, match=re.escape(texts.MSG_GENERIC))`, values
    `== reset_dataset()`.
  - the `restore_dataset` event: `[t[1] for t in fn.targets] == ["load"]`, `fn.show_progress == "hidden"`,
    `fn.concurrency_limit is None`, inputs are exactly the `BrowserState`, outputs are the same 6 blocks (by `_id`, same
    order) as the outputs of `load_dataset`; calling `await fn.fn("ds1")` returns the success values.
  - `"restore_dataset"` is added to the parametrized list of `test_the_public_events_exist`.
- **texts** (`tests/unit/frontend/texts_test.py`): `DESCRIPTION` ends with the new sentence and no longer contains
  `"clears the dataset"`.
- **Integration (pairs)**:
  - `frontend_client_backend_api_test.py` (real client → real backend): upload the sample, then `get_dataset(id)` → same
    `dataset_id`, `rows == 200`, the `SAMPLE_KINDS` kinds, and the same preview as the upload; `get_dataset("unknown-id")`
    → `DatasetExpiredError`.
  - `frontend_handlers_client_test.py` (handlers → real client, `make_client` stub): `restore_dataset("ds1", client)` with
    a stub that answers `DatasetResponseFactory.build()` → the expected `LoadedDataset`; the stub saw one `GET` to
    `/api/v1/datasets/ds1`.
  - `frontend_ui_handlers_test.py` (UI → real handlers and client): `restore_for_ui` success values (`dataset_id` and
    `"rows"` text in the summary, like the existing load test); a 404 `dataset_not_found` stub → `UserWarning` with
    `MSG_DATASET_EXPIRED` and `reset_dataset()` values; extend
    `test_the_page_callbacks_reach_the_backend_through_the_real_handlers` with a stub branch for `GET` and a call of the
    `restore_dataset` callback (returns `"ds9"` first). Adding to that test is allowed; keep its existing assertions.
  - `main_app_test.py` (combined app): upload the sample through `/api/v1/datasets`, then `GET /api/v1/datasets/<id>` →
    200 and the same JSON as the upload.
  Integration coverage ≥ 95%, unit 100% (CI gates; never lower them).

## Acceptance criteria
1. Every case above is covered by a test that was seen failing first; all existing tests pass unchanged except the ones
   this SPEC names as extended.
2. `GET /api/v1/datasets/{id}` answers the upload's shape, 404 `dataset_not_found` when gone, needs no key.
3. Browser check by the student (local run, then on Render after the merge):
   load the sample → reload (F5) → the summary and preview come back, the chat is empty, the key field is empty; paste the
   key and ask a question → it works without uploading again. Clear the file field (×) → reload → nothing comes back.
   Restart the server (or wait for the TTL with a small `ANALYST_DATASET_TTL_S`, e.g. 60) → reload → the expired toast
   (only for the TTL case; after a restart the id is unreadable and the page simply starts empty).
   Two tabs: load the sample in tab A, upload another CSV in tab B, reload A → B's dataset shows (Decision 6).
4. CI green with the existing coverage gates; pre-commit green.
