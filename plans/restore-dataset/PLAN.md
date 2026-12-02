# Restore-dataset plan: keep the dataset id across a page reload

Branch: `feature/restore-dataset` (from `master`). One branch, one PR at the end, built in 2 sessions (S1, S2), then the
student's browser check.
Spec: `specs/restore-dataset/SPEC.md` (the source of truth). `specs/frontend/SPEC.md` and `specs/agent-api/SPEC.md` are
already updated to point to it. **No spec or plan file is changed by an implementing session.**

## Where to work
In the repo folder, on branch `feature/restore-dataset`.
- At the start, check `git branch --show-current` is `feature/restore-dataset` and `git status` is clean; if not, stop
  and report.
- Never switch branches, never `git stash`, never push. Run `uv sync` first.
- The tokensave hooks may print "os error 32" (file in use) or a "detached HEAD" error. They do not block the commit;
  ignore them. All pre-commit and commit-msg hooks must pass; never use `--no-verify` or `SKIP=`.
- Never run `ruff format` on the whole repo by hand (it rewrites code blocks in `specs/*.md`). Use the pre-commit hook or
  format only the Python files you changed. Stage files **by name**; nothing under `specs/` or `plans/` in any commit.

## Read first (every session)
1. `CLAUDE.md` (TDD, test conventions, quality gates, uv only, code style). It overrides anything here.
2. `specs/restore-dataset/SPEC.md`, all of it. Code and texts in code blocks and tables are exact: copy them, do not
   reword. The "Verified Gradio facts" are already checked: do not re-check them with web searches and do not design
   around them.
3. Only the source and test files named for your session below, and the test helpers:
   `tests/shared/factories/{api,frontend,frames,config}.py`, `tests/unit/mocks.py`, `tests/unit/frontend/conftest.py`,
   `tests/unit/backend/api/conftest.py`, `tests/integration/conftest.py`.

## Rules
- **TDD.** For every unit: write the test, run it, see it fail for the right reason (a missing name or a wrong value,
  not an avoidable typo), then write the smallest code that passes. Record each failure reason for the session report.
- **Never lose or weaken a test.** Every existing test must pass unchanged. The only existing tests you may touch are
  the ones the SPEC names as extended: the `backend` fixture (one line), the `api_name` list of
  `test_the_public_events_exist`, and `test_the_page_callbacks_reach_the_backend_through_the_real_handlers` (add a stub
  branch and a call; keep its assertions). Add new tests as new functions.
- Small functions: ruff complexity ≤ 5, nesting ≤ 3. Comments and docstrings ≤ 3 lines, no volatile values in them
  (point to `specs/restore-dataset/SPEC.md` instead). No new `noqa`.
- Factories for data (`XFactory.build(...)`), `mocker.patch.object` / `mocker.spy` / `mocker.create_autospec` for mocks
  (never `@mock.patch`), fixtures in the nearest `conftest.py`, `*_test.py` files hold only tests (module-level
  constants and small helper functions like the existing ones are fine). Reuse before adding. No
  `@pytest.mark.unit`/`integration` (the directory sets it).
- `src/llm_data_analyst/frontend/` never imports `llm_data_analyst.backend`.
- Conventional commits (`feature(scope): ...`, `test(scope): ...`, `docs(scope): ...`, `refactor(scope): ...`; scope ≥ 3
  chars, subject 10–100 chars, no final full stop, body ≥ 30 chars), ending with the `Co-Authored-By` line your harness
  gives. Commit after each step with the message given; every commit green (pre-commit + `uv run pytest -m unit`).
- **Stop rule.** You implement; you do not design. If something is not decided in the SPEC or this plan, if the SPEC
  contradicts the code, if an existing test fails, or a library behaves differently from the SPEC, **stop and report**
  (what, where, the options you see). Do not choose, do not change the SPEC or this plan, do not add fields, files,
  settings, texts or dependencies that are not listed.
- Do not call the real Groq API and do not read any `.env` file. Tests use fakes only. Never print or log a key.

---

## Session S1: backend endpoint, client, handler

### Step 1.1: `GET /api/v1/datasets/{dataset_id}`
Files: `src/llm_data_analyst/backend/api/routes.py`; tests `tests/unit/backend/api/routes_test.py`.
1. **Red.** Add the SPEC "Test cases" → routes tests to `routes_test.py`, after the upload tests. Use the existing
   `client`, `store` and `dataset_id` fixtures and `UPLOAD_URL`; add a module helper
   `_dataset_url(dataset_id: str) -> str` next to `_messages_url` returning `f"{UPLOAD_URL}/{dataset_id}"`.
   For the "body of a stored frame" test, compare with `describe_dataset(DataFrameFactory.build())` (import
   `describe_dataset` from `llm_data_analyst.backend.data.summary`): `rows`, `[{"name": c.name, "kind": c.kind} ...]`,
   `preview`. Compare the JSON body to those values the way the existing tests do (dates in the factory frame, if any,
   come back as ISO strings; if the comparison needs a conversion you cannot see in an existing test, stop and report).
   For "upload then GET": post `CsvFactory.build()`, GET the returned id, assert `get.json() == upload.json()`.
   For "goes through the store": `spy = mocker.spy(store, "get")`, GET, `spy.assert_called_once_with(dataset_id)`.
   Run `uv run pytest tests/unit/backend/api/routes_test.py`: the new tests fail with 404 `not_found` (no such route) and
   the `DELETE` test with 404 instead of 405. Record it.
2. **Green.** SPEC "Backend" exactly: `_DATASET_ERRORS`, `get_dataset`, `_dataset_response`, and `upload_dataset` ending
   with `return _dataset_response(store.add(df), df)`. Add `import pandas as pd`. Run the whole file: all green,
   including the existing upload tests and `test_wrong_method_is_405_and_keeps_allow` (unchanged).
Commit: `feature(api): add an endpoint that reads a stored dataset again`.

### Step 1.2: `BackendClient.get_dataset`
Files: `src/llm_data_analyst/frontend/client.py`; tests `tests/unit/frontend/client_test.py`.
1. **Red.** Add the SPEC "Test cases" → client tests as new functions at the end of the upload/ask "happy path" group
   (after `test_the_timeout_is_passed_on`) and the error ones after `test_dataset_not_found_is_a_dataset_expired_error`.
   Use `DatasetResponseFactory.build()` / `ErrorResponseFactory.build(code=...)` bodies and `RecordingTransport`.
   "Empty body": `request.content == b""`. "No key header": `"x-groq-api-key" not in request.headers`. The timeout:
   `request.extensions["timeout"]["read"] == TIMEOUT_S`. The POST test: call `upload_dataset` then `ask` (set
   `transport.response` before each), assert `[r.method for r in transport.requests] == ["POST", "POST"]`.
   Run: the `get_dataset` tests fail with `AttributeError` (no `get_dataset`); the POST test passes at once (it guards the
   refactor; say so in the report). Record it.
2. **Green.** SPEC "Frontend client" exactly: `_dataset_url`, `_send(method, url, ...)` with `self._http.request(...)`,
   `upload_dataset`/`ask` passing `"POST"`, `get_dataset`. Keep the comment in `_send`. Run the whole file.
Commit: `feature(frontend): let the backend client read a stored dataset`.

### Step 1.3: `restore_dataset` handler
Files: `src/llm_data_analyst/frontend/handlers.py`; tests `tests/unit/frontend/handlers_test.py`,
`tests/unit/frontend/conftest.py` (the one fixture line).
1. **Red.** In `conftest.py`, add `mock.get_dataset.return_value = DatasetInfoFactory.build()` to the `backend` fixture.
   In `handlers_test.py` add a `# ---- restore_dataset` section after the `load_dataset` tests with the SPEC "Test cases"
   → handlers tests. For "same as `load_dataset`": set one `info = DatasetInfoFactory.build(dataset_id="ds7")` as both
   `backend.get_dataset.return_value` and `backend.upload_dataset.return_value`, then
   `assert await restore_dataset("ds7", backend) == await load_dataset(csv_file, backend, MAX_BYTES)`, and
   `backend.get_dataset.assert_awaited_once_with("ds7")`. For propagation: `error = DatasetExpiredError(texts.MSG_DATASET_EXPIRED)`
   as `side_effect`, `pytest.raises(DatasetExpiredError)` and `caught.value is error`; the same with
   `RequestFailedError(texts.MSG_GENERIC)` (parametrize the two).
   Run: fails with `ImportError` (no `restore_dataset`). Record it.
2. **Green.** SPEC "Frontend handlers" exactly: `_loaded(info)`, `load_dataset` using it, `restore_dataset`. Run the
   whole file and `uv run pytest -m unit`.
Commit: `feature(frontend): add the restore-dataset use case`.

### S1 done when
`uv run pre-commit run --all-files`, `uv run pytest -m unit` and `uv run pytest -m integration` are green; unit coverage
`uv run pytest -m unit --cov --cov-report=term-missing` is 100%; 3 commits. Give the session report.

---

## Session S2: page, integration tests, docs

### Step 2.1: description text
Files: `src/llm_data_analyst/frontend/texts.py`; tests `tests/unit/frontend/texts_test.py`.
1. **Red.** One test: `texts.DESCRIPTION.endswith("Reloading the page brings your dataset back while the server still
   holds it, but starts a new chat.")` and `"clears the dataset" not in texts.DESCRIPTION`. Run: fails (old sentence).
2. **Green.** `DESCRIPTION` exactly as in the SPEC. `ui_test.py` (`texts.DESCRIPTION in markdown`) passes unchanged.
Commit: `feature(frontend): say in the page description that a reload keeps the dataset`.

### Step 2.2: `BrowserState` and the restore event
Files: `src/llm_data_analyst/frontend/ui.py`; tests `tests/unit/frontend/ui_test.py`.
1. **Red.** Add the SPEC "Test cases" → ui tests; add `"restore_dataset"` to the `api_name` list of
   `test_the_public_events_exist`. Helpers already exist (`component`, `event`); find the browser state with
   `component(demo, gr.BrowserState)`. Import `DATASET_STORAGE_KEY` and `restore_for_ui` from `ui`; `warnings` from the
   standard library. Group the new tests: the constant and component test after `test_dataset_info_is_hidden_at_the_start`,
   the `restore_for_ui` tests after the `load_for_ui` tests, the event tests after
   `test_clearing_the_file_field_resets_the_dataset`.
   For "success equals `load_for_ui`": `info = DatasetInfoFactory.build(dataset_id="ds7")`, set it as both
   `backend.get_dataset.return_value` and `backend.upload_dataset.return_value`, then
   `await restore_for_ui("ds7", backend) == await load_for_ui(str(csv_file), backend, UI_MAX_BYTES)`.
   For the event's outputs: `[b._id for b in event(demo, "restore_dataset").outputs] == [b._id for b in
   event(demo, "load_dataset").outputs]`.
   Run: fails with `ImportError` (no `DATASET_STORAGE_KEY`/`restore_for_ui`). Record it.
2. **Green.** SPEC "UI" exactly: the constant (with its one-line comment), `_dataset_values`, `load_for_ui` using it,
   `restore_for_ui`, the `BrowserState`, `import functools` and the `demo.load(functools.partial(...))` line after
   `file_field.clear(...)` (no closure: a closure pushed `build_ui` over ruff C901).
   **Resume note (2026-12-02):** the first S2 run stopped here on C901. Its Red tests and Green code are uncommitted in the
   working tree; continue from them (replace the `restore` closure with the partial), do not redo the step.
   Run `uv run pytest tests/unit/frontend` and `uv run pytest -m unit`.
   If mypy rejects a call (for example the `demo.load` keyword types), stop and report; do not add `type: ignore`.
Commit: `feature(frontend): bring the dataset back after a page reload`.

### Step 2.3: integration tests (pairs)
Files: `tests/integration/{frontend_client_backend_api,frontend_handlers_client,frontend_ui_handlers,main_app}_test.py`.
Fixtures only in `tests/integration/conftest.py` (reuse `backend_client`, `make_client`, `record_and_reply`,
`received_requests`, `combined_app_client`; add nothing unless a test cannot be written without it, then stop and
report).
1. Write the SPEC "Test cases" → Integration tests. In `frontend_client_backend_api_test.py` reuse `_upload_sample` and
   `SAMPLE_KINDS`; compare the preview with the upload's (`restored.preview == uploaded.preview`). In
   `frontend_handlers_client_test.py` use `make_client(record_and_reply(received_requests, httpx.Response(200,
   json=DatasetResponseFactory.build())))` and assert `[(r.method, r.url.path) for r in received_requests] ==
   [("GET", "/api/v1/datasets/ds1")]`. In `frontend_ui_handlers_test.py`, the stub in
   `test_the_page_callbacks_reach_the_backend_through_the_real_handlers` gets a first branch: `request.method == "GET"` →
   `DatasetResponseFactory.build(dataset_id="ds9")`; call `await _callback(demo, "restore_dataset")("ds9")` and assert
   its first value is `"ds9"` (add it to the existing `assert sample[0] == uploaded[0] == "ds9"` as `restored[0]`).
2. These pass at once if S1 and step 2.2 are right. For each new test: run it; if it passes without having failed,
   break the code under test on purpose (e.g. make `get_dataset` call the `/messages` URL, or make `restore_for_ui`
   return `no_change(6)` always), see it fail, restore the code, run again. Say so in the report.
3. Coverage: `uv run pytest -m integration --cov --cov-report=term-missing` ≥ 95%.
Commit: `test(frontend): cover restoring a dataset across client, handlers, page and app`.

### Step 2.4: README and a local smoke run
Files: `README.md`.
1. SPEC "Docs" exactly: replace the one sentence in "Web page" (rewrap that paragraph so no line is over 120 characters;
   words of the other sentences unchanged) and add the two lines to the `Endpoints` block. Nothing else.
2. Smoke run (no key needed): `uv run uvicorn llm_data_analyst.main:app --port 8000` in the background; then
   `curl -s -F "file=@src/llm_data_analyst/frontend/assets/sample_sales.csv" http://127.0.0.1:8000/api/v1/datasets`
   (note the `dataset_id`), `curl -s http://127.0.0.1:8000/api/v1/datasets/<dataset_id>` (expect the same JSON, `"rows":200`)
   and `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8000/api/v1/datasets/unknown` (expect `404`). Stop the
   server. Put the outputs (shortened) in the report.
3. Final gates: `uv run pre-commit run --all-files`, `uv run pytest -m unit --cov --cov-report=term-missing` (100%),
   `uv run pytest -m integration --cov --cov-report=term-missing` (≥ 95%). Compare the settings classes with
   `.env.example`: nothing changed, nothing to add.
Commit: `docs(readme): describe the dataset that survives a page reload and the new endpoint`.

### S2 done when
All three gates green; unit 100%, integration ≥ 95%; 4 commits; the smoke run passed. Give the session report.

---

## Browser check (the student, after S2; the key is typed only by the student, into the page)
SPEC "Acceptance criteria" item 3, step by step:
1. `uv run uvicorn llm_data_analyst.main:app --port 8000`, open `http://127.0.0.1:8000`, Ctrl+F5.
2. Click "Load sample data" → press F5 → the summary (200 rows, 10 columns) and the preview come back; the chat and the
   key field are empty; no toast.
3. Paste the key, ask "How many orders came from each city?" → it answers without a new upload.
4. Clear the file field (×) → F5 → nothing comes back, no toast.
5. Stop the server, start it with `ANALYST_DATASET_TTL_S=60` (PowerShell: `$env:ANALYST_DATASET_TTL_S=60` before the
   command), load the sample, wait more than 60 s, F5 → the toast "Your data session expired. Upload the file again." and
   an empty page; F5 again → no toast.
6. Restart the server without a load → F5 → the page starts empty with no toast (the old id cannot be read after a
   restart).
7. Two tabs: load the sample in tab A; in tab B upload any other CSV; F5 in tab A → B's dataset shows (accepted).
If step 2 shows nothing (the load event did not see the saved id), stop and report what DevTools → Application →
Local Storage shows for `llm_data_analyst_dataset_id`; do not guess a fix.
Then the student opens the PR (body from `.github/pull_request_template.md`), runs `gh pr checks <number> --watch` until
green, and merges. After Render redeploys, repeat steps 2–3 on the live URL.

## Sessions (how this plan is run)
Two fresh Sonnet sessions, in order, in the repo folder, on branch `feature/restore-dataset`. Between them the student
has the work reviewed (Opus) and says "next". Each session reads "Read first", does only its steps, keeps all gates green,
commits per step and ends with the report below. Do not open a PR, do not push.

| Session | Steps | Delivers |
|---|---|---|
| S1 backend + client + handler | 1.1–1.3 | `GET /api/v1/datasets/{id}`, `BackendClient.get_dataset`, `restore_dataset` |
| S2 page + tests + docs | 2.1–2.4 | new description, `BrowserState` + `restore_for_ui` + load event, integration tests, README, smoke run |

**Starting prompt (paste into each session; replace N and the steps):**
> You are implementing session SN of `plans/restore-dataset/PLAN.md` (steps: …) in this repo, on branch
> `feature/restore-dataset`. Check that branch is checked out and the tree is clean; do not switch branches, do not use
> git stash, do not push. Run `uv sync` first. Read `CLAUDE.md`, `specs/restore-dataset/SPEC.md` and
> `plans/restore-dataset/PLAN.md` fully, then only the files the plan names for your steps. You implement exactly what
> the SPEC and PLAN say; you do not design. Follow the Stop rule: if anything is undecided or contradictory, stop and
> report instead of choosing. Work test-first: for every unit, write the failing test, run it and see it fail for the
> right reason, then write the minimal code. Do not call the real Groq API, do not read any `.env` file, never print a
> key. Do not touch steps outside your session. When done, run `uv run pre-commit run --all-files`,
> `uv run pytest -m unit` and `uv run pytest -m integration`, commit, and give the report from the plan's
> "Session report".

## Session report (end of every session)
List: files created/changed; tests added or extended and, for each group, that it was seen failing first (with the
failure reason) or, for a test that passed at once, how it was made to fail; commands run and their results (S1 and S2:
coverage numbers; S2: the `curl` output); anything you were unsure about or stopped on; any deviation from the SPEC
(there should be none).

## Not in this plan
More workers or instances, SQLite or Redis, keeping the chat or the key, a per-tab id. See the SPEC "Out of scope".
