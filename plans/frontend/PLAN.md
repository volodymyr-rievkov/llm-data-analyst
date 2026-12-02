# Frontend plan: Gradio UI and the single-process app

Branch: `frontend` (rebased onto `master` after `data-tools`, `agent-api` and `answer-quality` were merged). One branch, one
PR at the end, built in 4 sessions (S1–S4), plus S5 only if the browser check needs it.
Spec: `specs/frontend/SPEC.md` (the source of truth). Backend contract: the SPEC's "Backend contract" section; the real code
is in `src/llm_data_analyst/backend/api/{app,deps,errors,routes,schemas}.py`.

## Where to work
In the repo folder, on branch `frontend`. The student switches to it before the session (`git switch frontend`) when no
other session is using the folder.
- At the start, check `git branch --show-current` is `frontend` and `git status` is clean; if not, stop and report.
- Never switch branches, never `git stash`, never push. Run `uv sync` first.
- The tokensave post-commit hooks may print an "os error 32" (file in use) or a "detached HEAD" error. Those hooks do not
  block the commit; ignore them. All pre-commit and commit-msg hooks must pass; never use `--no-verify` or `SKIP=`.

## Read first (every session)
1. `CLAUDE.md` (TDD, test conventions, quality gates, uv only, code style). It overrides anything here.
2. `specs/frontend/SPEC.md`, all of it. Texts and code in code blocks and tables are exact: copy them, do not reword.
   The "Verified Gradio facts" are already checked: do not re-check them with web searches, and do not design around them.
3. Only the source and test files named for your session below, and the test helpers: `tests/shared/factories/*`,
   `tests/shared/png.py`, `tests/unit/mocks.py`, `tests/unit/conftest.py`, `tests/integration/conftest.py`.
4. Lab 8 is the model for the frontend code and tests (copy patterns, never import from it). Its folder is
   `..\..\Лабораторна робота №8\llm-text-corrector\`. The files to read are named per step.

## Rules
- **TDD.** For every unit: write the test, run it, see it fail for the right reason (not an import error you could have
  avoided), then the smallest code that passes. Record each failure reason for the session report.
- **Never lose or weaken a test.** Every existing test must pass unchanged. (The plan changes no existing test.)
- Small functions: ruff complexity ≤ 5, nesting ≤ 3. Comments and docstrings ≤ 3 lines, no volatile values in them (point
  to the SPEC instead).
- Factories for data (`XFactory.build(...)`), `mocker.patch.object` or `mocker.create_autospec` for mocks (never
  `@mock.patch`), fixtures in the nearest `conftest.py`, unit-only reusable mocks in `tests/unit/mocks.py`. Reuse before
  adding. No `@pytest.mark.unit`/`integration` (the directory sets it).
- `src/llm_data_analyst/frontend/` never imports `llm_data_analyst.backend` (only `main.py` does). Tests may.
- Conventional commits (`feature(scope): ...`, `test(scope): ...`, `docs(scope): ...`; scope ≥ 3 chars, subject 10–100
  chars, no final full stop, body ≥ 30 chars), with the `Co-Authored-By` line your harness gives. Commit after each step;
  every commit green (pre-commit + the unit tests).
- **Stop rule.** You implement; you do not design. If something is not decided in the SPEC or this plan, if the SPEC
  contradicts the code, or a library behaves differently from what the SPEC says, **stop and report** (what, where, the
  options you see). Do not choose, do not change the SPEC or this plan, do not add fields, files, settings, texts or
  dependencies that are not listed.
- Do not call the real Groq API and do not read any `.env` file. Tests use fakes only. Never print or log a key.

---

## Session S1: foundation (settings, texts, errors, models, sample data)

### Step 1.1: shared URL check
Files: `src/llm_data_analyst/settings_utils.py` (new), `src/llm_data_analyst/backend/config.py`;
tests `tests/unit/settings_utils_test.py` (new).
1. Tests first (SPEC "Test cases" → settings_utils).
2. Code: move the body of `_check_base_url` into `require_http_url` (SPEC "Shared URL check"); `_check_base_url` returns
   `require_http_url(value)`. Run `uv run pytest tests/unit/backend/config_test.py`: it must pass unchanged.
Commit: `feature(config): move the http URL check into shared settings utils`.

### Step 1.2: Gradio dependency, texts, errors
Files: `pyproject.toml`/`uv.lock` (via uv), `src/llm_data_analyst/frontend/{__init__,texts,errors}.py` (new);
tests `tests/unit/frontend/{__init__,texts_test,errors_test}.py` (new).
1. `uv add "gradio>=6.32.0"`. Check `uv.lock` resolved `gradio` to **6.32.0** (`uv tree --package gradio --depth 0` or read
   the lock). Another version → stop and report (the SPEC's Gradio facts were checked on 6.32.0).
2. Tests first: SPEC "Test cases" → texts; errors: `message` attribute and `str(error)`, the class tree
   (`DatasetExpiredError` is a `RequestFailedError` is a `FrontendError`).
3. Code: `texts.py` and `errors.py` exactly as in the SPEC (module docstring of one line each, like lab 8).
Commit: `feature(frontend): add gradio, user texts and frontend errors`.

### Step 1.3: frontend settings
Files: `src/llm_data_analyst/frontend/config.py` (new), `.env.example`, `tests/shared/factories/config.py` (extend);
tests `tests/unit/frontend/config_test.py` (new).
Read lab 8: `src/llm_text_corrector/frontend/config.py`, `tests/unit/frontend/config_test.py`.
1. Tests first (SPEC "Test cases" → config). Use the existing `clean_env` fixture (`tests/unit/conftest.py`). For the
   `.env.example` check, read the file the same way `tests/unit/backend/config_test.py` does (`ENV_EXAMPLE` path) and
   assert each of the five frontend lines from the SPEC is present.
2. Code: `FrontendSettings` (SPEC "Configuration"; `SettingsConfigDict(env_prefix="ANALYST_", env_file=".env",
   extra="ignore", frozen=True)`), `get_frontend_settings()` with `@lru_cache`, `charts_dir()`. Append the SPEC's
   `.env.example` block at the end of `.env.example`.
3. `FrontendSettingsFactory(ModelFactory[FrontendSettings])` in `tests/shared/factories/config.py`, pinning
   `backend_url = "http://backend.test"`, `request_timeout_s = 5.0`, `max_upload_bytes = 5_000_000`.
Commit: `feature(frontend): add frontend settings and env example entries`.

### Step 1.4: response models
Files: `src/llm_data_analyst/frontend/models.py` (new); tests `tests/unit/frontend/models_test.py` (new).
1. Tests first (SPEC "Test cases" → models). Add `TINY_PNG: bytes` (a valid 1×1 PNG) to `tests/shared/png.py`, built
   once at import with `struct` and `zlib` (signature, `IHDR` 1×1 8-bit RGB, one `IDAT` of `zlib.compress(b"\x00\xff\x00\x00")`,
   `IEND`, each chunk with its CRC). In `models_test.py`, one test asserts `png_size(TINY_PNG) == (1, 1)`.
2. Code: SPEC "Models", exactly.
Commit: `feature(frontend): add the response models of the page`.

### Step 1.5: sample dataset
Files: `src/llm_data_analyst/frontend/assets/{__init__.py,sample_sales.csv}` (new);
tests `tests/unit/frontend/assets/{__init__.py,sample_sales_test.py}` (new).
1. Tests first (SPEC "Test cases" → sample CSV), then `assets/__init__.py` (SPEC "Sample dataset").
2. Generate the CSV with this script. Save it in the **scratchpad** (never in the repo) and run
   `uv run python <scratchpad>/make_sample.py src/llm_data_analyst/frontend/assets/sample_sales.csv` from the repo root.
   Commit only the CSV. Run it twice into the scratchpad and compare: the output must be identical (it is seeded).
```python
"""Writes the synthetic sample CSV to the path given as the only argument (seeded, so the output is always the same)."""

import csv
import datetime as dt
import random
import sys

CITIES = ["Львів", "Київ", "Одеса", "Харків", "Дніпро", "Вінниця"]
PRODUCTS = {
    "Coffee": [("Espresso beans", 14.5), ("Ground coffee", 9.9), ("Coffee capsules", 6.4)],
    "Tea": [("Green tea", 5.2), ("Black tea", 4.8), ("Herbal tea", 6.1)],
    "Sweets": [("Chocolate bar", 2.3), ("Cookies", 3.7)],
    "Dishes": [("Mug", 8.0), ("Teapot", 24.9)],
}
PAYMENTS = ["card", "cash", "online"]
ROWS = 200
OUTLIER_ROW = 137
OUTLIER_QUANTITY = 250

rng = random.Random(42)
start = dt.date(2025, 1, 1)
with open(sys.argv[1], "w", encoding="utf-8", newline="") as file:
    writer = csv.writer(file, lineterminator="\n")
    writer.writerow(
        ["order_id", "date", "city", "category", "product", "quantity", "unit_price", "discount", "payment", "returned"]
    )
    for order_id in range(1, ROWS + 1):
        category = rng.choice(list(PRODUCTS))
        product, price = rng.choice(PRODUCTS[category])
        quantity = OUTLIER_QUANTITY if order_id == OUTLIER_ROW else rng.randint(1, 10)
        discount = "" if order_id % 23 == 0 else rng.choice([0, 0, 5, 10, 15])
        writer.writerow(
            [
                order_id,
                (start + dt.timedelta(days=rng.randrange(365))).isoformat(),
                rng.choice(CITIES),
                category,
                product,
                quantity,
                f"{price:.2f}",
                discount,
                rng.choice(PAYMENTS),
                "true" if rng.random() < 0.08 else "false",
            ]
        )
```
   Expected (checked when this plan was written): 12 972 bytes, first data row
   `1,2025-04-25,Київ,Coffee,Espresso beans,5,14.50,0,online,false`, 20 rows with `returned` = `true`. Different →
   stop and report.
3. Check the wheel holds the CSV: `uv build --wheel --out-dir <scratchpad>/dist`, then list the wheel
   (`uv run python -c "import zipfile,sys; print([n for n in zipfile.ZipFile(sys.argv[1]).namelist() if n.endswith('.csv')])" <wheel>`).
   It must list `llm_data_analyst/frontend/assets/sample_sales.csv`; if not, stop and report. Do not commit `dist`.
Commit: `feature(frontend): add the synthetic sample sales dataset`.

### S1 done when
`uv run pre-commit run --all-files`, `uv run pytest -m unit` and `uv run pytest -m integration` are green; 5 commits.

---

## Session S2: client and handlers

### Step 2.1: shared test data
Files: `tests/shared/factories/api.py` (new), `tests/shared/factories/frontend.py` (new). No `src` change, so no red step
here; these are used by the tests of 2.2 and 2.3 (and seen failing there).
- `api.py`: wire bodies (plain dicts) built from the **backend** schemas so they cannot drift from the API:
  `DatasetResponseFactory.build(**overrides) -> dict` (via `DatasetResponse(...).model_dump()`; default: id `"ds1"`, 2 rows,
  columns `city` text and `qty` number, a 2-row preview with one `None`), `AnswerResponseFactory.build(answer=..., steps=...,
  charts=...) -> dict` (default: one ok step, no charts; `AnswerResponseFactory.chart(id=1, title="Sales")` returns one
  `ChartOut` dict with `png_base64` of `TINY_PNG`), `ErrorResponseFactory.build(code="provider_error") -> dict`
  (`detail` = `"backend detail"`).
- `frontend.py`: frontend models with sane defaults: `DatasetInfoFactory`, `ToolStepFactory`, `ChartImageFactory`
  (png = `TINY_PNG`), `AnswerFactory` (`.build(answer=..., steps=..., charts=...)`). Static `build` methods like
  `tests/shared/factories/chat.py`.

### Step 2.2: `BackendClient`
Files: `src/llm_data_analyst/frontend/client.py` (new); tests `tests/unit/frontend/client_test.py` (new),
`tests/unit/frontend/conftest.py` (new: fixtures).
Read lab 8: `frontend/client.py`, `tests/unit/frontend/client_test.py`.
1. Tests first (SPEC "Test cases" → client). A fixture builds a `BackendClient("http://backend.test", 5, http)` over
   `httpx.AsyncClient(transport=httpx.MockTransport(handler))` and records the requests; close the `AsyncClient` in the
   fixture teardown. For "the key is not in the error", use a key like `gsk_secret_ключ` (non-ASCII → `UnicodeEncodeError`)
   and a transport that raises `httpx.ConnectError(f"failed for {key}")`.
2. Code: SPEC "Client" exactly. Helpers (each tiny): `_json_object`, `_error_for(response)`, `_rate_limit_message(response)`,
   `_send(...)` (one place that catches the transport errors), `_parse(model, response)`.
Commit: `feature(frontend): add the backend HTTP client`.

### Step 2.3: handlers
Files: `src/llm_data_analyst/frontend/handlers.py` (new); tests `tests/unit/frontend/handlers_test.py` (new).
Read lab 8: `frontend/handlers.py`, `tests/unit/frontend/handlers_test.py`.
1. Tests first (SPEC "Test cases" → handlers). The client is `mocker.create_autospec(BackendClient, instance=True)` (a
   fixture in `tests/unit/frontend/conftest.py`), its methods returning factory-built models. Upload files are written to
   `tmp_path`; `charts_dir` is `tmp_path / "charts"`. A file of exactly `max_bytes` bytes: write `b"a" * max_bytes` with a
   small `max_bytes` (e.g. 10).
2. Code: SPEC "Handlers" exactly. Helpers: `_is_header_safe(key)`, `_checked_key(api_key)`, `_preview_rows(info)`,
   `_entries(text, answer, charts_dir)`.
Commit: `feature(frontend): add the upload and ask use cases`.

### S2 done when
All three gates green; 2 commits (step 2.1 is committed together with step 2.2).

---

## Session S3: UI and the combined app

### Step 3.1: `ui.py`
Files: `src/llm_data_analyst/frontend/ui.py` (new); tests `tests/unit/frontend/ui_test.py` (new).
Read lab 8: `frontend/ui.py`, `tests/unit/frontend/ui_test.py` (how it finds components in `demo.blocks` and events in
`demo.fns`, and checks `trigger_after`, `api_visibility`, `concurrency_limit`).
1. Tests first (SPEC "Test cases" → ui). Find events by `fn.api_name`; the lock and unlock steps by `trigger_after`
   (unlock's `trigger_after` is the `ask` function's id; `ask`'s is the lock's id). The two triggers of `ask` are in
   `fn.targets` (a `click` and a `submit`). Catch the expired warning with `pytest.warns(UserWarning, match=...)`.
   Call callbacks directly (`await fn.fn(...)`), with an autospec client and `tmp_path` as `charts_dir`.
2. Code: SPEC "Page", "UI" and the event table, exactly. Layout with `gr.Row()` where the SPEC says "a row".
Commit: `feature(frontend): add the Gradio page`.

### Step 3.2: `main.py`
Files: `src/llm_data_analyst/main.py` (new); tests `tests/unit/main_test.py` (new).
Read lab 8: `src/llm_text_corrector/main.py`, `tests/unit/main_test.py` (copy its tests and adapt them).
1. Tests first (SPEC "Test cases" → main). Patch `main.get_frontend_settings` with `FrontendSettingsFactory.build(...)`,
   `main.create_api`, `main.build_ui`, `main.BackendClient`, `main.charts_dir` with `mocker.patch.object`.
   `build_ui` must be called with `(client, settings, charts_dir())`.
2. Code: SPEC "`main.py`".
3. Run the real app once: `uv run uvicorn llm_data_analyst.main:app --port 8000` in the background; `curl`
   `http://127.0.0.1:8000/api/health` (expect `{"status":"ok"}`) and `http://127.0.0.1:8000/` (expect 200 and the page
   title in the HTML); upload the sample through the API:
   `curl -F "file=@src/llm_data_analyst/frontend/assets/sample_sales.csv" http://127.0.0.1:8000/api/v1/datasets`
   (expect 200, `"rows":200`). Stop the server. No key is needed for any of this.
Commit: `feature(app): serve the API and the Gradio page from one app`.

### S3 done when
All three gates green; 2 commits; the three `curl` checks passed (put their output in the report).

---

## Session S4: integration tests, docs, coverage

### Step 4.1: integration tests (pairs)
Files (new): `tests/integration/frontend_client_backend_api_test.py`, `frontend_handlers_client_test.py`,
`frontend_ui_handlers_test.py`, `main_app_test.py`. Fixtures go into `tests/integration/conftest.py` (extend it, do not
create another); reuse `fake_groq`, `GroqReplyFactory`, `SettingsFactory`, the factories of step 2.1.
Read lab 8: `tests/integration/{frontend_client_backend_api,frontend_handlers_client,frontend_ui_handlers,main_app}_test.py`.
- The real-backend fixture: `settings = SettingsFactory.build(groq_base_url=fake_groq.base_url)`, `app = create_api()`,
  `app.dependency_overrides[get_settings] = lambda: settings`, then
  `async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:` yield
  `BackendClient("http://backend.test", 5, http)`.
- The scripted ask (SPEC "Integration" first bullet):
  ```python
  fake_groq.reply(
      GroqReplyFactory.tool_calls([("aggregate", {"group_by": ["city"], "agg": "count"})]),
      GroqReplyFactory.tool_calls([("make_chart", {"kind": "bar", "x": "city", "y": "quantity", "agg": "sum"})]),
      GroqReplyFactory.content("Done."),
  )
  ```
  Assert:
  `[s.tool for s in answer.steps] == ["aggregate", "make_chart"]`, no step is an error, one chart whose `png` starts with
  `PNG_SIGNATURE`, `answer.answer == "Done."`, and every Groq request has `Authorization: Bearer <key>` and the key in no
  other header or body.
- Upload of the sample: expected kinds = the list in SPEC "Sample dataset".
- If a scripted reply shape is rejected by the backend (the test shows an error step), stop and report; do not change the
  backend.
These tests pass at once if S2–S3 are right; write each, run it, and if one passes without having failed, break the
code under test on purpose (e.g. swap two lines) to see it fail, then restore. Say so in the report.
Commit: `test(frontend): add integration tests for client, handlers, page and app`.

### Step 4.2: README and coverage
- README: replace the run command section so the first command is
  `uv run uvicorn llm_data_analyst.main:app --port 8000` (open `http://127.0.0.1:8000`), keep the API-only command as the
  second; add a "Web page" section (5–8 lines): what the page does, the sample data button and its columns, the key field,
  charts with download, that a reload clears the session, settings pointer (`ANALYST_BACKEND_URL`,
  `ANALYST_REQUEST_TIMEOUT_S` in `.env.example`). Keep every other section.
- Compare `FrontendSettings` and `Settings` fields with `.env.example`: every field listed once.
- Coverage as in CI: `uv run pytest -m unit --cov --cov-report=term-missing` = 100%,
  `uv run pytest -m integration --cov --cov-report=term-missing` ≥ 95%. Never lower a threshold; if a line cannot be
  covered, stop and report.
Commit: `docs(readme): describe the web page and how to run the combined app`.

### S4 done when
All gates green, coverage numbers in the report, README and `.env.example` match both settings classes.

---

## Session S5 (only if the student reports that a chat chart has no download button)
Not started unless the student says so after the browser check. Then the SPEC is changed first (by Opus with the student),
and S5 follows that change. The planned fallback: a `gr.File(label="Charts", file_count="multiple", interactive=False)`
under the chat, filled with the `image_path`s of all chart entries in `chat_state`, emptied by Clear chat and by a dataset
reset.

---

## Session S6: unlock Send after a failed question (bug from the browser check)
**Bug (student, browser check 2026-12-02):** with an empty key field, pressing Send shows the error and then Send stays
disabled for the rest of the session. With a valid key everything works.
**Cause (checked in Gradio 6.32.0 source):** `ask_for_ui` raises `gr.Error` (`MSG_ENTER_KEY`). The unlock step is a
`.then(...)` on `ask`, but the browser code (`gradio/templates/frontend/assets/Blocks-*.js`, the `catch` of the event loop)
runs only the `.failure(...)` steps after an error. `.then` steps run only after a success. The old SPEC fact "`.then` runs
even when it raised" was wrong; the SPEC is already corrected ("Verified Gradio facts" → Correction, the event table and
"Test cases" → ui). The same happens for every other `gr.Error` from `ask` (no dataset, empty question, wrong key, Groq
errors, timeouts).
**Fix:** register the unlock twice on the `ask` dependency: keep `asked.then(unlock, ...)` and add
`asked.failure(unlock, ...)`, with the same function, `outputs=send_button` and `api_visibility="private"`. Change nothing
else (no change to `ask_for_ui`, the lock, texts or handlers).

### Step 6.1: regression test, then the fix
Files: `tests/unit/frontend/ui_test.py`, `src/llm_data_analyst/frontend/ui.py`.
1. **Red.** In `ui_test.py`, the helper `step_after(demo, fn)` unpacks exactly one step after `ask`; with two unlock steps
   it would break. Replace it with a helper `steps_after(demo, fn) -> list[BlockFunction]` (all functions whose
   `trigger_after == fn._id`). Update `test_send_is_locked_before_ask_and_unlocked_after_it` and
   `test_lock_and_unlock_are_private_and_the_lock_skips_the_queue` to check **every** unlock step (same assertions as today
   for each: `fn() == gr.update(interactive=True)`, outputs `[send._id]`, `api_visibility == "private"`). Keep all their
   other assertions. Add `test_send_is_unlocked_after_a_failed_question`: after `ask` there are exactly two steps, one with
   `trigger_only_on_failure is True` and one with both `trigger_only_on_success` and `trigger_only_on_failure` False.
   Run `uv run pytest tests/unit/frontend/ui_test.py`: the new test must fail because there is no failure step yet (record
   the message). The two updated tests must still pass (they check the same thing on a list with one item).
2. **Green.** In `build_ui`, add the `.failure` unlock next to the `.then` unlock. Use one named local function for the
   unlock (e.g. `unlock_send`) so the two registrations share it, and update the comment above the lock so it says the unlock
   runs after a success (`.then`) and after an error (`.failure`). Keep comments to 3 lines at most, without Gradio version
   numbers (point to the SPEC).
3. Integration tests: no change expected; run them.
4. Run the three gates and the unit coverage (`uv run pytest -m unit --cov --cov-report=term-missing` = 100%).
Commit: `fix(frontend): unlock the send button when a question fails`, with a body that names the cause (Gradio runs
`.then` only after a success) and the `Co-Authored-By` line.

### Step 6.2: browser re-check (student)
`uv run uvicorn llm_data_analyst.main:app --port 8000`. With the key field empty, press Send: the error shows and Send is
active again. Then a wrong key ("Check your Groq API key."), then a valid key: Send unlocks after each. Then one normal
question still works end to end.

### S6 done when
All three gates green; unit coverage 100%; 1 commit; the session report names the new and changed tests and the failure
seen in the red step. The student's browser re-check passes.

---

## Session S7: no error box, English-only page (browser check after S6)
**Bugs (student, browser check 2026-12-02):**
1. Sending without a key or dataset shows the message, but the chat and the question field stay covered by an "Error"
   box ("Помилка") that must be closed by hand.
2. Gradio's own texts follow the browser language (file drop zone "Перетягніть файл...", "Помилка"); the page must be
   English only.

**Cause and decision:** the SPEC is already updated ("Verified Gradio facts" → Error box and UI language; "UI" →
`load_for_ui`/`ask_for_ui`/`no_change`; "`main.py`" → English-only page; "Test cases" → ui, main, integration). In short:
the page callbacks stop raising `gr.Error`; they show `gr.Warning(message, title=texts.ERROR_TITLE)` and return
`no_change(n)`. `main.py` gets the pure ASGI `EnglishPageMiddleware` that puts `ENGLISH_LOCALE_SCRIPT` after `<head>` in the
page HTML. The S6 `.then`/`.failure` unlock stays as it is.

Requirement change: the tests that expected `gr.Error` change in the same session (CLAUDE.md allows it when the spec
changes; say so in the report). Keep every other assertion of those tests (messages, no request sent, inputs unchanged).

### Step 7.1: callbacks warn instead of raising
Files: `src/llm_data_analyst/frontend/{texts,ui}.py`; tests `tests/unit/frontend/{texts_test,ui_test}.py`,
`tests/integration/frontend_ui_handlers_test.py`.
1. **Red.**
   - `texts_test.py`: `ERROR_TITLE == "Error"` (fails: no attribute).
   - `ui_test.py`: add a test for `no_change(n)` (`n` times `gr.update()`, also `0` → `()`). Change
     `test_load_for_ui_turns_a_failure_into_a_gradio_error`, `test_ask_for_ui_turns_a_failure_into_a_gradio_error` and
     `test_ask_for_ui_turns_a_failed_pre_check_into_a_gradio_error` to: no exception, `pytest.warns(UserWarning,
     match=re.escape(message))`, result equals `no_change(6)` / `no_change(7)`; rename them to say "warning" instead of
     "gradio error" (e.g. `..._shows_a_warning_and_changes_nothing`). Keep their other assertions.
   - `frontend_ui_handlers_test.py`: change `test_a_backend_error_becomes_a_gradio_alert_with_the_mapped_text` and
     `test_a_load_error_becomes_a_gradio_alert` the same way (the mapped text in the warning, the no-change values).
   - Run them: they must fail because `gr.Error` is raised / `no_change` and `ERROR_TITLE` do not exist. Record it.
2. **Green.** `texts.ERROR_TITLE`; `no_change` in `ui.py`; `load_for_ui` and `ask_for_ui` as in the SPEC. Keep the
   `DatasetExpiredError` branch as it is. Run the three gates.
   Checking the title: `gr.Warning` outside an event only emits a `UserWarning`; the title is not visible there. Do not try
   to assert it beyond what the SPEC asks (patch nothing in Gradio).
Commit: `fix(frontend): show failures as a warning toast instead of an error box`.

### Step 7.2: English-only page
Files: `src/llm_data_analyst/main.py`; tests `tests/unit/main_test.py`, `tests/integration/main_app_test.py`; fixtures
in the nearest `conftest.py` only.
1. **Red.** Unit (SPEC "Test cases" → main, the "English page" part). Drive the middleware with a tiny app (e.g. a
   `FastAPI()` with a few routes, or a hand-written ASGI app for the chunked body and the `content-encoding` case) through
   `TestClient`/`httpx.ASGITransport`; check the body and `content-length`. For the lifespan pass-through, call the
   middleware with a `{"type": "lifespan"}` scope and a fake inner app that records it was called with the same scope,
   receive and send. Integration (`main_app_test.py`): the page has the script before the first `<script type="module"`.
   Run them: they fail on the missing names / missing script.
2. **Green.** SPEC "`main.py`" → English-only page, exactly (names, script text, rules). Small helpers so each function
   stays at complexity ≤ 5. No `BaseHTTPMiddleware`.
3. Coverage: unit 100%, integration ≥ 95%.
Commit: `fix(app): make the whole page English whatever the browser language`.

### Step 7.3: browser re-check (student)
`uv run uvicorn llm_data_analyst.main:app --port 8000`, reload with Ctrl+F5. Send with an empty key and no dataset: a
toast with the message, no "Error" box over the chat or the question, Send active. A non-CSV upload: a toast, the
previous dataset stays. All Gradio texts in English (file drop zone, toasts) even with a Ukrainian browser. One normal
question still works, including a chart download.

### S7 done when
All three gates green; unit coverage 100%, integration ≥ 95%; 2 commits; the report lists the changed tests (requirement
change) and the red step of each. The student's browser re-check passes.

---

## Session S8: no share button, chart files named after their title (browser check after S7)
**Requests (student, browser check 2026-12-02):**
1. The chat (and the chart images in it) show a "share" button that answers "Must be on Spaces": it only works on Hugging
   Face Spaces. Remove it.
2. Every downloaded chart is `chart_1.png` (ids restart at 1 per question, and the backend limit `ANALYST_MAX_CHARTS` is
   per question), so downloads collide in the browser. Name each file after the chart title plus a short unique part.

**Decision:** the SPEC is already updated ("Verified Gradio facts" → Share buttons; "Page" item 5 and `CHAT_BUTTONS`;
"Handlers" → Chart file names, `chart_file_stem`, `save_chart`; "Test cases" → handlers, ui; Acceptance 2). No backend
change, no new setting.

Requirement change: tests that assert the old `chart_<id>.png` name change in the same session (say so in the report):
`tests/unit/frontend/handlers_test.py` (`test_save_chart_writes_a_png_named_after_the_id`, the ask-success test that
expects `chart_3.png`) and `tests/integration/frontend_handlers_client_test.py` (expects `chart_3.png`). Keep their other
assertions (a valid PNG, the folder per chart, the entry order). `tests/unit/frontend/ui_test.py` builds its own
`chart_1.png` file for `render_chat`; that is test data, leave it.

### Step 8.1: chart file names
Files: `src/llm_data_analyst/frontend/handlers.py`; tests `tests/unit/frontend/handlers_test.py`,
`tests/integration/frontend_handlers_client_test.py`.
1. **Red.** Tests for `chart_file_stem` (every example of SPEC "Test cases" → handlers, one parametrized test, plus the
   40-char cut with no trailing `_`). Change the `save_chart` name test to the new rule: the name is
   `f"{chart_file_stem(title)}_{path.parent.name[:6]}.png"` for a factory chart with a known title. Change the
   "same id" test so it also asserts the two file names differ. Change the two `chart_3.png` assertions to the stem of
   the factory chart's title + `_` + the first 6 chars of the folder name (refer to the built object, not a literal).
   Run: they fail on the missing `chart_file_stem` / the old name. Record it.
2. **Green.** SPEC "Chart file names" exactly (constants, `chart_file_stem`, `save_chart`). Update the `save_chart` comment
   if it no longer fits (≤ 3 lines, no volatile values).
3. README "Web page" section: replace `` (`chart_<id>.png`) `` with a short note that the file is named after the chart
   title. Nothing else in the README.
Commit: `fix(frontend): name chart downloads after the chart title`.

### Step 8.2: no share button
Files: `src/llm_data_analyst/frontend/ui.py`; tests `tests/unit/frontend/ui_test.py`.
1. **Red.** In the existing chatbot test (`test_chatbot_has_its_label_and_height`, or a new test next to it), assert the
   chatbot's `buttons == CHAT_BUTTONS` and that `"share"` is not in it. Run: fails (Gradio's default includes "share").
2. **Green.** `CHAT_BUTTONS` and `buttons=CHAT_BUTTONS` on the `gr.Chatbot`, as in the SPEC. Do not change the
   `gr.Image` buttons in `render_chat` (already `["download", "fullscreen"]`).
3. Gates and coverage: unit 100%, integration ≥ 95%.
Commit: `fix(frontend): hide the share button of the chat`.

### Step 8.3: browser re-check (student)
`uv run uvicorn llm_data_analyst.main:app --port 8000`, Ctrl+F5. No "share" button on the chat nor on a chart image
(copy buttons stay). Ask two questions that each make a chart: the downloads are named after the chart titles with
different suffixes; a Ukrainian chart title gives a Cyrillic file name. If a chart image still shows "share", stop and
report (do not guess another fix).

### S8 done when
All three gates green; unit coverage 100%, integration ≥ 95%; 2 commits; the report lists the changed tests (requirement
change) and each red step. The student's browser re-check passes.

---

## Session S9: hide Gradio's own Share (chart messages) and Clear (chat) buttons (browser check after S8)
**Findings (student, browser check 2026-12-02):**
1. A chart message in the chat still shows "share". Cause (checked in the Gradio bundle): the chatbot hard-codes a share
   button on every message that holds a component; no option turns it off (`buttons` on the chatbot or the image does not).
2. The chat shows its own "Clear" (trash) button, besides the page's "Clear chat". It is always drawn (no option) and
   clears only what the chatbot shows, not `conversation_state`/`chat_state`, so the next question would bring the old chat
   back. The student wants it gone.

**Decision:** the SPEC is already updated ("Verified Gradio facts" → Chat message buttons; "Page" item 5; "UI" constants
`CHAT_ELEM_ID`, `HIDDEN_CHAT_BUTTONS`, `PAGE_CSS`; "`main.py`" mount with `css=PAGE_CSS`; "Test cases" → ui, main,
integration; Acceptance 2). Hide both with CSS scoped to the chatbot's `elem_id`. Keep `CHAT_BUTTONS` from S8 (it removes
the toolbar share) and the `gr.Image` buttons in `render_chat` as they are.

### Step 9.1: the CSS and where it is used
Files: `src/llm_data_analyst/frontend/ui.py`, `src/llm_data_analyst/main.py`; tests `tests/unit/frontend/ui_test.py`,
`tests/unit/main_test.py`, `tests/integration/main_app_test.py`.
1. **Red.**
   - `ui_test.py`: the chatbot has `elem_id == CHAT_ELEM_ID`; `PAGE_CSS` equals the literal in SPEC "Test cases" → ui.
     Put the `elem_id` assertion next to the S8 share test (extend `test_chatbot_has_no_share_button` or add one beside it).
   - `main_test.py`: `create_app` mounts with `css=PAGE_CSS`. Do not patch `mount_gradio_app`; assert on the mounted
     Blocks: the `main_build_ui` fixture returns a `gr.Blocks`, and after `create_app()` its `.css == PAGE_CSS`. Reuse the
     existing fixtures.
   - `main_app_test.py`: `GET /config` returns JSON whose `"css"` equals `PAGE_CSS`. Use the existing
     `combined_app_client` fixture.
   - Run: they fail on the missing names / `css` being `""`. Record it.
2. **Green.** Constants and `elem_id` in `ui.py` exactly as in the SPEC; `css=PAGE_CSS` in `main.py` (import it from
   `llm_data_analyst.frontend.ui`). If mypy rejects a type, annotate (as S8 did for `CHAT_BUTTONS`); keep the values exact.
3. README "Web page" section: rewrap the paragraph that S8 changed so no line is over 120 characters. Words unchanged.
4. Gates and coverage: unit 100%, integration ≥ 95%.
Commit: `fix(frontend): hide the chat's own share and clear buttons`.
Never run `ruff format` on the whole repo by hand (it rewrites the code blocks in `specs/*.md`); use the pre-commit hook or
format only the Python files you changed. No file under `specs/` or `plans/` may be in the commit.

### Step 9.2: browser re-check (student)
`uv run uvicorn llm_data_analyst.main:app --port 8000`, Ctrl+F5. A chart message shows download (and fullscreen on the
image) but no share; the chat has no trash/Clear button; copy buttons stay; "Clear chat" still works. If a hidden button
still shows, check its tooltip text (that is its `aria-label`) and report it; do not guess another fix.

### S9 done when
All three gates green; unit coverage 100%, integration ≥ 95%; 1 commit; the report lists the new and changed tests and the
red step. The student's browser re-check passes.

---

## Session S10: remove the stray divider right of the chart download button (browser check after S9)
**Finding (student, 2026-12-02):** a thin "|" sits right of the download button of a chart message. Cause (Gradio CSS):
the bar draws a divider after every button that is not `:last-child`; the Share button hidden in S9 is still the last
child, so the download link keeps its divider.
**Decision:** the SPEC is already updated ("Verified Gradio facts" → Download divider; "UI" → `DOWNLOAD_DIVIDER` and the
new `PAGE_CSS`; "Test cases" → ui). One more selector in the same CSS rule; nothing else changes.

### Step 10.1
Files: `src/llm_data_analyst/frontend/ui.py`; tests `tests/unit/frontend/ui_test.py`.
1. **Red.** Change the literal in `test_page_css_hides_the_chats_own_share_and_clear_buttons` to the new SPEC literal (a
   requirement change; say so) and rename the test to also say "download divider". Run it: it fails because `PAGE_CSS`
   lacks the divider selector. The `main_test.py` and `main_app_test.py` tests compare with `PAGE_CSS` itself, so they need
   no change; run them too.
2. **Green.** `DOWNLOAD_DIVIDER` and `PAGE_CSS` exactly as in the SPEC.
3. Gates and coverage: unit 100%, integration ≥ 95%.
Commit: `fix(frontend): hide the divider next to the chart download button`.
Never run `ruff format` on the whole repo; stage files by name; nothing under `specs/` or `plans/` in the commit.

### Step 10.2: browser re-check (student)
Ctrl+F5 on the running page: no "|" right of a chart's download button; the download still works; Share and Clear stay
hidden.

### S10 done when
All three gates green; unit 100%, integration ≥ 95%; 1 commit; the report names the changed test and its red step.

---

## Session S11: real Groq key link, space above the chart title (browser check after S10)
Branch: `fix/frontend-chart-title-key-link` (from `master`; the earlier sessions are merged).
**Findings (student, 2026-12-02):**
1. A chart's title (the `gr.Image` label) is drawn over the upper part of the chart. Cause (Gradio CSS): the label has the
   class `float`, `label.float { position: absolute }`, so it sits on the picture.
2. The key field shows the Groq keys address as plain text. Lab 8 shows a real link (`info` is rendered as Markdown).
**Decision:** the SPEC is already updated ("Verified Gradio facts" → Chart title; "Texts" → `KEY_URL`, `KEY_INFO`; "UI" →
`CHART_TITLE` and the new `PAGE_CSS`; "Test cases" → texts, ui). No new setting, no backend change.

### Step 11.1: key link
Files: `src/llm_data_analyst/frontend/texts.py`; tests `tests/unit/frontend/texts_test.py`.
1. **Red.** Test `KEY_URL` and that `KEY_INFO` is the Markdown link built from it (SPEC literal). Run: fails (no `KEY_URL`).
   `ui_test.py` (`key_box.info == texts.KEY_INFO`) stays unchanged.
2. **Green.** `KEY_URL` and `KEY_INFO` exactly as in the SPEC.
Commit: `fix(frontend): show the groq key page as a real link`.

### Step 11.2: space above the chart title
Files: `src/llm_data_analyst/frontend/ui.py`; tests `tests/unit/frontend/ui_test.py`.
1. **Red.** Change the literal in `test_page_css_hides_the_chats_own_share_and_clear_buttons` to the new SPEC literal (a
   requirement change; say so) and rename it to also mention the chart title. Run: fails because `PAGE_CSS` lacks the rule.
   `main_test.py` and `main_app_test.py` compare with `PAGE_CSS` itself; run them too.
2. **Green.** `CHART_TITLE` and `PAGE_CSS` exactly as in the SPEC.
Commit: `fix(frontend): give the chart title its own space above the image`.

### Step 11.3: gates and browser re-check (student)
`uv run pre-commit run --all-files`, `uv run pytest -m unit --cov` (100%), `uv run pytest -m integration --cov` (≥ 95%).
Then `uv run uvicorn llm_data_analyst.main:app --port 8000`, Ctrl+F5: "Get a free key" is a clickable link to
console.groq.com/keys; a chart's title is a line above the image with a small gap and covers nothing; Share, Clear and the
divider stay hidden; the download works. If the title still overlaps, report what DevTools shows for the label; do not
guess another fix.
Never run `ruff format` on the whole repo; stage files by name; nothing under `specs/` or `plans/` in the code commits.

### S11 done when
All three gates green; unit 100%, integration ≥ 95%; 2 commits; the report names the new and changed tests and each red step.

---

## Sessions (how this plan is run)
Four fresh Sonnet sessions, in order, in the repo folder, on branch `frontend`. Between sessions the student has the work
reviewed (Opus) and says "next". Each session reads "Read first", does only its steps, keeps all gates green, commits per
step and ends with the report below. Do not open a PR, do not push.

| Session | Steps | Delivers |
|---|---|---|
| S1 foundation | 1.1–1.5 | `settings_utils`, gradio dep, `texts`, `errors`, `FrontendSettings`, `.env.example`, `models`, sample CSV |
| S2 client + handlers | 2.1–2.3 | test factories, `BackendClient`, `load_dataset`/`ask_question` and the formatting helpers |
| S3 page + app | 3.1–3.2 | `ui.py`, `main.py`, a local smoke run with `curl` |
| S4 integration + docs | 4.1–4.2 | four integration test files, README, coverage |
| S6 bug fix | 6.1–6.2 | Send unlocks after a failed question (`.failure` unlock next to `.then`) |
| S7 bug fixes | 7.1–7.3 | warning toasts instead of error boxes; English-only page (ASGI middleware) |
| S8 small fixes | 8.1–8.3 | chart files named after their title; no share button |
| S9 small fix | 9.1–9.2 | CSS hides Gradio's own Share (chart messages) and Clear (chat) buttons |
| S10 nit | 10.1–10.2 | CSS hides the stray divider right of the chart download button |
| S11 small fixes | 11.1–11.3 | Groq key hint is a real link; the chart title no longer covers the chart |

**Starting prompt (paste into each session; replace N and the steps):**
> You are implementing session SN of `plans/frontend/PLAN.md` (steps: …) in this repo, on branch `frontend`. Check that
> branch is checked out and the tree is clean; do not switch branches, do not use git stash, do not push. Run `uv sync`
> first. Read `CLAUDE.md`, `specs/frontend/SPEC.md` and `plans/frontend/PLAN.md` fully, then only the files the plan names
> for your steps. You implement exactly what the SPEC and PLAN say; you do not design. Follow the Stop rule: if anything
> is undecided or contradictory, stop and report instead of choosing. Work test-first: for every unit, write the failing
> test, run it and see it fail for the right reason, then write the minimal code. Do not call the real Groq API, do not
> read any `.env` file, never print a key. Do not touch steps outside your session. When done, run
> `uv run pre-commit run --all-files`, `uv run pytest -m unit` and `uv run pytest -m integration`, commit, and give the
> report from the plan's "Session report".

## Session report (end of every session)
List: files created/changed; tests added and, for each group, that it was seen failing first (with the failure reason);
commands run and their results (S3: the `curl` output; S4: the coverage numbers); anything you were unsure about or
stopped on; any deviation from the SPEC (there should be none).

## Verification (after S4, Opus and the student)
```
uv run pre-commit run --all-files
uv run pytest -m unit --cov --cov-report=term-missing
uv run pytest -m integration --cov --cov-report=term-missing
```
**Browser check (the student's own; the key is typed only by the student, into the page):**
`uv run uvicorn llm_data_analyst.main:app --port 8000`, open `http://127.0.0.1:8000`, paste the key, click
"Load sample data", ask the five example questions. Check: the dataset info shows 200 rows and 10 columns; tool calls are
collapsed and open on click; the split bar chart and the line chart appear in the chat; the download button saves
`chart_<id>.png`; the Ukrainian question gets a Ukrainian answer; "Clear chat" keeps the dataset; clearing the file field
hides the dataset info; a wrong key gives "Check your Groq API key.". If the download button is missing → S5.
Then the student opens the PR (body from `.github/pull_request_template.md`), and `gh pr checks <number> --watch` runs
until green. The **student merges**.

## Not in this plan
- The deploy step (`deploy` branch) still mentions 8 tools; the backend has 7 now. Fix it when that branch is rebased.
- Streaming answers, a charts panel (except S5), a pre-check of the question length.
