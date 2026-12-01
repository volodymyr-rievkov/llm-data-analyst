# Agent + API plan: LLM client, agent loop, HTTP endpoints

Branch: `agent-api` (cut from `master` after step 1 was merged). One branch, one PR at the end, built in 4 sessions (below),
then 3 review-fix sessions R1–R3 (last section; **S1–S4 are done**, only R1–R3 remain).
Spec: `specs/agent-api/SPEC.md` (the source of truth). Step 1 spec: `specs/data-tools/SPEC.md`.

## Read first
1. `CLAUDE.md` (TDD, test conventions, quality gates, uv-only, code style). It overrides anything here.
2. `specs/agent-api/SPEC.md`, all of it: "Verified facts", "Interfaces" and "Fixed texts" are exact, copy them. Then the step 1
   code you will call: `backend/tools/registry.py` (`tool_schemas`, `execute`), `backend/domain/{errors,models}.py`,
   `backend/data/{loader,store,summary}.py`, `backend/tools/cells.py` (`format_cell`, `NAME_CHARS`), `backend/config.py`,
   `backend/delimiters.py`, and the test helpers `tests/shared/factories/*`, `tests/integration/conftest.py`.
3. Lab 8 files to copy ideas from (never import): `llm/client.py`, `llm/groq.py`, `api/{app,deps,errors,schemas}.py`, and the
   tests `tests/unit/backend/llm/groq_test.py`, `tests/integration/groq_client_http_test.py`, `tests/integration/api_service_test.py`.
4. Library calls you are unsure about: look them up with context7 (FastAPI, httpx, pytest-httpserver) before using them.
   The Groq facts are already verified in the SPEC; do not re-check them and do not call Groq.

## Lab context (for a fresh agent)
Lab 9 of an NLP course: an LLM agent that answers questions about an uploaded CSV by calling tools. Step 1 built the
data layer and 7 tools (no LLM). This step adds the LLM, the agent loop and the HTTP API. Step 3 adds the Gradio UI that
calls this API over HTTP; step 4 deploys. The UI will import nothing from `backend`.

## Rules
Same as step 1 (`plans/data-tools/PLAN.md`, "Rules"): TDD with the failing run seen first, small functions (ruff complexity
≤ 5, nesting ≤ 3), factories, `mocker.patch.object`, comments ≤ 3 lines, conventional commits with body ≥ 30 chars,
uv only. Never lose or weaken a test. Never put a real key in code, tests, logs, docs or commits.
- **Stop rule.** You implement; you do not design. If something is not decided in the SPEC, if the SPEC contradicts the
  existing code, or if a library behaves differently from what the SPEC says, **stop and report it** (what, where, the
  options you see). Do not choose, do not change the SPEC or this plan yourself, do not add fields, files or settings that
  are not listed.
- Do not call the real Groq API and do not read any `.env` file. Tests use fakes only.

## Target layout
```
src/llm_data_analyst/backend/
  llm/{__init__,client,groq}.py      LLMClient port, GroqClient
  agent/{__init__,prompts,messages,loop}.py
  api/{__init__,app,deps,errors,routes,schemas}.py
  domain/errors.py, models.py        (extend)
  config.py                          (extend)
tests/shared/scripted_llm.py         ScriptedLLM (used by unit and integration)
tests/shared/factories/{chat,groq}.py  ChatMessage/ToolCall/AssistantTurn factories, GroqReplyFactory; extend config.py
tests/integration/conftest.py        `fake_groq` fixture (extend the existing file)
```
`messages.py`: `clean_conversation`. `loop.py`: `run_agent`. `prompts.py`: the constants from the SPEC and `build_system_prompt`.

## Step 0: tooling (own commit)
- `uv add fastapi httpx uvicorn python-multipart`; `uv add --dev pytest-asyncio pytest-httpserver httpx2`. Keep `uv.lock` committed.
- In `pyproject.toml` add `asyncio_mode = "auto"` and `asyncio_default_fixture_loop_scope = "function"` under
  `[tool.pytest.ini_options]` (as lab 8 does). Add a mypy override only if a library truly lacks types.
- `uv run pre-commit run --all-files` and `uv run pytest` stay green.

## Step 1: domain, models, settings
- Tests first: the new errors (`InvalidMessagesError`, `MessageTooLongError`, `MissingApiKeyError`, `InvalidApiKeyError`,
  `RateLimitedError`, `ProviderError`, `ProviderTimeoutError`, `MalformedToolCallError`, `AgentTimeoutError`), each with the
  `code` and `default_detail` from the SPEC table, all under `AnalystError`. Models `ChatMessage`, `ToolCall`,
  `AssistantTurn`, `StepRecord`, `AgentResult` exactly as in "Interfaces". Settings: new fields, types, defaults, env override,
  rejections, the timeout ordering validator.
- Then code. Extend `.env.example` and `SettingsFactory` with every new setting in the same commit (the step 1 test fails otherwise).

## Step 2: messages cleaning
- Tests first (SPEC "Messages from the client"), then `agent/messages.py`: `clean_conversation(messages, settings)`.

## Step 3: system prompt
- Tests first (SPEC "System prompt"), then `agent/prompts.py`: the constants from SPEC "Fixed texts" and "System prompt" verbatim,
  and `build_system_prompt(rows, columns)`.

## Step 4: Groq client
- Test helpers first: `tests/shared/factories/groq.py` (`GroqReplyFactory`), then tests with `httpx.MockTransport` (SPEC
  "GroqClient" list), then `llm/client.py` (port) and `llm/groq.py`. Split parsing into small helpers: `_payload`,
  `_raise_for_status`, `_parse_turn`, `_parse_tool_calls`.
- Integration `tests/integration/groq_client_http_test.py` with the `fake_groq` fixture (add it to `tests/integration/conftest.py`).

## Step 5: agent loop
- Helpers first: `tests/shared/scripted_llm.py`, `ChatMessageFactory`, `ToolCallFactory`, `AssistantTurnFactory`.
- Tests first with `ScriptedLLM` (SPEC "Agent loop" list; one test per item), then `agent/loop.py` in small functions:
  `_parse_arguments`, `_run_tool_call`, `_run_step`, `_limit_reached_result`, and `run_agent` with the `asyncio.timeout`.
- Run `execute` with `asyncio.to_thread`. Test that the event loop is not blocked (a second coroutine makes progress while
  a slow tool runs; patch `execute` with a function that sleeps).
- Integration `tests/integration/agent_tool_registry_test.py` (real tools, real dataset, `ScriptedLLM`).

## Step 6: API
- Tests first (SPEC "Routes/deps/errors"): `api/schemas.py`, `api/errors.py` (copy lab 8's `_status_for` MRO trick),
  `api/deps.py`, `api/routes.py`, `api/app.py`. Unit tests use `fastapi.testclient.TestClient` with
  `app.dependency_overrides` for the LLM client and the agent runner.
- Integration `tests/integration/api_agent_test.py`: `with TestClient(app)` (runs the lifespan), upload then ask, fake Groq
  server behind the real `GroqClient`.

## Step 7: coverage
- Check as in CI: `uv run pytest -m unit --cov --cov-report=term-missing` = 100%,
  `uv run pytest -m integration --cov --cov-report=term-missing` ≥ 95%. Never lower a threshold (stop and ask).

## Step 8: docs
- README: settings pointer, run command, `curl` examples with a placeholder key. Re-check `.env.example` against `Settings`.

## Sessions (how this plan is run)
Four fresh Sonnet sessions, in order, on branch `agent-api`. Between sessions the student has the work reviewed (Opus) and
says "next". Each session: read the files in "Read first", do only its steps, finish with `uv run pre-commit run --all-files` and
`uv run pytest -m unit` green, commit in small steps, and end with the report below. Do not open a PR.

| Session | Steps | Delivers |
|---|---|---|
| S1 foundations | 0, 1, 2, 3 | deps, errors, models, settings + `.env.example` + `SettingsFactory`, `agent/messages.py`, `agent/prompts.py` |
| S2 LLM client | 4 | `GroqReplyFactory`, `llm/client.py`, `llm/groq.py`, `fake_groq` fixture, `groq_client_http` integration test |
| S3 agent loop | 5 | `ScriptedLLM`, chat/turn factories, `agent/loop.py`, `agent_tool_registry` integration test |
| S4 API + docs | 6, 7, 8 | `api/*`, `api_agent` integration test, coverage numbers, README |

**Starting prompt (paste into each session; replace N and the steps):**
> You are implementing session SN of `plans/agent-api/PLAN.md` (steps: …) in this repo, on branch `agent-api`. Read `CLAUDE.md`,
> `specs/agent-api/SPEC.md` and `plans/agent-api/PLAN.md` fully, then only the files the plan names for your steps. You implement
> exactly what the SPEC and PLAN say; you do not design. Follow the Stop rule in the plan's Rules: if anything is undecided or
> contradictory, stop and report instead of choosing. Work test-first: for every unit, write the failing test, run it and see it
> fail for the right reason, then write the minimal code. Do not touch steps outside your session. When done, run
> `uv run pre-commit run --all-files` and `uv run pytest -m unit`, commit, and give the report from the plan's "Session report".

S1 also covers "Step 0". S2–S4 start from the previous session's commits.

## Session report (end of every session)
List: the files created/changed; the tests added or changed and, for each group, that it was seen failing first (with the
failure reason); the commands run and their results; anything you were unsure about or stopped on; any deviation from the SPEC
(there should be none).

## Verification (after S4, run by Opus and the student)
```
uv run pre-commit run --all-files
uv run pytest -m unit --cov --cov-report=term-missing
uv run pytest -m integration --cov --cov-report=term-missing
```
**Manual real-key run (student, with Opus).** The key belongs to the student: it is read from the student's shell environment or
git-ignored `.env`, never typed into chat, never printed, never in a command line that is echoed. A throwaway script in the
scratchpad (not committed) starts the app, uploads a small CSV (`;` delimiter, Ukrainian text), asks a two-tool question and a
chart question, and prints only the answer, step names and PNG size. No request headers are printed (HTTP-client tracebacks
include them). It also confirms that Groq accepts the second request of a tool round trip (assistant `tool_calls` with
`content: null`, then `tool` messages). If it does not, report it; do not guess a fix. If the key is not available, the final
report says so plainly instead of claiming the run passed. After the student opens the PR: `gh pr checks <number> --watch` until
green. The **student merges**.

## Final report must state
Tests added or changed and that each was seen failing first, coverage numbers, whether the real-key run happened, and any
SPEC change with the reason.

---

# Review fixes (after S1–S4; sessions R1–R3)
S1–S4 are done (code on this branch, tests green). A review with a real Groq key found one bug and several usage/latency
problems. The SPEC above is **already updated** with the decided behaviour (`Messages from the client` rule 2 and 4, `Groq
adapter` rate limit and usage log, `Domain errors` (`Retry-After`), `Settings`, `Tool schemas sent to the model`, the system
prompt rules, `Test cases`). Same rules as above apply (TDD, Stop rule, no real Groq calls, no `.env` reads).
These are SPEC changes made on purpose, so the new tests replace old ones where the old behaviour changed (the old
"too-long checked on all messages" test is rewritten to the new rule; say so in the report, never just delete it).

**Why (one line each, so you can judge edge cases):**
- A long earlier assistant answer (> 2000 chars) made every later question fail with 422: the chat died after one long table.
- One question costs about 3K tokens on a free Groq key that allows only 8K tokens per minute, so a 429 comes quickly, and
  Groq sends a `Retry-After` header (seen: 8 s and 21 s) that the code ignored.
- Real calls take 0.4–0.8 s, so 60/120 s timeouts only make a failure last longer. Reasoning effort `low` gave the same
  answers with stable 2 calls per question. About 90% of every prompt is the tool schemas.

## Fix F1: conversation length (session R1)
- Files: `agent/messages.py`, `tests/unit/backend/agent/messages_test.py`.
- Write the regression tests first (SPEC "Messages cleaning" list, the "Regression" part) and see them fail with
  `MessageTooLongError`; then implement rules 2 and 4 of "Messages from the client". Keep the functions small.
- Rewrite the old test that expected rejection of a long non-last message; note it in the report.

## Fix F2: system prompt rules (session R1)
- Files: `agent/prompts.py`, `tests/unit/backend/agent/prompts_test.py`.
- Add `RULE_SCHEMA` and `RULE_COMPLETE` verbatim and the joining order from SPEC "System prompt". Tests import the constants.

## Fix F3: spec formatting (session R1)
- `uv run ruff format --check .` reported only `specs/agent-api/SPEC.md` (the interfaces code block); that block is now
  formatted. Run the check; if it still reports a doc file, fix its code block the way `ruff format` shows (do not exclude
  files from ruff). Do not touch other prose.

## Fix F4: settings (session R2)
- Files: `config.py`, `.env.example`, `tests/shared/factories/config.py` (`SettingsFactory`), `tests/unit/backend/config_test.py`.
- New defaults and the new setting exactly as in the SPEC settings table (`REASONING_EFFORT=low`, `LLM_TIMEOUT_S=20`,
  `AGENT_TIMEOUT_S=45`, `MAX_STEPS=6`, new `RATE_LIMIT_RETRY_MAX_S=15`, `ge=0`). Update the existing default tests, and the
  `.env.example` entries (default and one-line note) in the same commit. Search the repo for other places that quote the
  old numbers (README, tests that rely on them) and fix them.

## Fix F5: Groq 429 retry and usage log (session R2)
- Files: `domain/errors.py` (`RateLimitedError.retry_after`), `llm/groq.py`, `api/deps.py` (`get_llm_client`),
  `tests/unit/backend/domain/errors_test.py`, `tests/unit/backend/llm/groq_test.py`, `tests/integration/groq_client_http_test.py`
  (one case: `Retry-After: 0` then success, patching nothing; keep it fast).
- Tests first, from SPEC "Groq adapter" (rate limit, usage log) and the "429 handling" / "Usage log" test list. Patch
  `asyncio.sleep` with `mocker.patch.object` so no test sleeps. Keep `GroqClient` functions small (one helper to read
  `Retry-After`, one to log usage); complexity ≤ 5.
- The retry lives inside `GroqClient.complete`; `run_agent` and the `LLMClient` port do not change.

## Fix F6: 429 header and compact schemas (session R3)
- Files: `api/errors.py` (the `Retry-After` header), `tools/registry.py` (`tool_schemas`), their unit tests
  (`tests/unit/backend/tools/registry_test.py` is extended; `tests/unit/backend/api/*`), `tests/integration/api_agent_test.py`
  (one case: a long earlier assistant message does not fail the ask, regression for F1 through the real app).
- Tests first from SPEC "Tool schemas sent to the model" and the "Routes/deps/errors" additions. The title-stripping helper
  must not drop the `title` **argument** of `make_chart`: write that test before the code.
- Also update `specs/data-tools/SPEC.md` only if it states that schemas carry `title`; otherwise leave it.
- README: the settings pointer and the `curl` examples stay valid; mention the `Retry-After` header on a 429. Re-check
  `.env.example` against `Settings`.

## Review-fix sessions
Three fresh Sonnet sessions, in order, on branch `agent-api`, each starting from the previous commits. The student has the work
reviewed between sessions and says "next".

| Session | Fixes | Delivers |
|---|---|---|
| R1 conversation + prompt | F1, F2, F3 | `agent/messages.py`, `agent/prompts.py`, SPEC formatting, tests |
| R2 settings + Groq client | F4, F5 | `config.py`, `.env.example`, `SettingsFactory`, `RateLimitedError.retry_after`, `llm/groq.py` retry and usage log, `api/deps.py` |
| R3 API + schemas + docs | F6 | `Retry-After` header, compact `tool_schemas()`, regression integration test, README, full gates |

**Starting prompt (paste into each session; replace N and the fixes):**
> You are implementing session RN of `plans/agent-api/PLAN.md`, section "Review fixes" (fixes: …), in this repo, on branch
> `agent-api`. Read `CLAUDE.md`, `specs/agent-api/SPEC.md` and `plans/agent-api/PLAN.md` fully, then only the files the plan names
> for your fixes. The SPEC is already updated for these fixes; you implement exactly what the SPEC and PLAN say and you do not
> design. If anything is undecided or contradictory, stop and report instead of choosing. Work test-first: for every unit,
> write the failing test, run it and see it fail for the right reason, then write the minimal code. Do not touch fixes outside
> your session, do not call the real Groq API, do not read any `.env` file. When done, run
> `uv run pre-commit run --all-files`, `uv run pytest -m unit` and `uv run pytest -m integration`, commit in small steps, and
> give the report from "Session report".

## Not in these sessions (decide later, with numbers)
- Shortening the descriptions of `aggregate` and `make_chart` (about 5K of the 9.5K schema characters). Measure the token
  count and the answer quality before and after; do it only with the student's agreement.
- Groq prompt caching: the usage log (F5) records `cached_tokens`, so the next real-key run shows whether the shared prefix
  (system prompt + tool schemas) is cached.
- A lighter model: `openai/gpt-oss-20b` at `low` matched `120b` at `low` on three questions, but it does not lower token use,
  so the default stays `openai/gpt-oss-120b`.
- Frontend (step 3) follow-up, on the `frontend` branch: its spec says `REQUEST_TIMEOUT_S` defaults to 130 "above the backend
  `AGENT_TIMEOUT_S` (120)". With `AGENT_TIMEOUT_S=45` set it to 55 and keep "UI timeout > backend deadline" true. Its error
  table may also show the `Retry-After` value to the user on `rate_limited`.

## Verification after R3 (Opus and the student)
Same commands as "Verification" above. Then a real-key run (the student's key, same rules as above) measuring one question and
a two-question burst: the logs show prompt/completion/cached tokens per call, a 429 with a short `Retry-After` is retried once,
and the answers match a hand calculation. The final report states the numbers actually seen.

## Real-key verification and follow-up changes (2026-12-01)
A real-key run (lab 8 key, `TestClient(create_api())`, throwaway script outside the repo) checked the branch: answers matched
pandas, the chart was right, the injected cell text was not followed, the long-history case (F1) returned 200, error codes were
correct and a real `uvicorn` answered `/api/health`. It found four things; each was fixed test-first, in its own commit.
- **429 retry did not fire.** Groq sent `Retry-After: 11`, above the limit of 10, so two burst requests failed. Fix: default
  `RATE_LIMIT_RETRY_MAX_S` 10 → 15. Re-run: 5 of 5 burst requests answered (one took 31 s because it waited).
- **Answer language drifted** (English question, Ukrainian data → Ukrainian answer). A stricter `RULE_STYLE` did not change
  `gpt-oss-120b` at `low`. Not fixed; left for the frontend stage (idea: detect the language in code and add one line to the prompt).
- **Needless `get_schema` calls** (about 1500 tokens each) although the prompt already lists the rows and columns. Rewording
  `RULE_SCHEMA` did not help. First the tool was hidden from `tool_schemas()`, then removed completely (it was dead code):
  `get_schema`, `NoArgs`, the hidden-tool filter and the "takes no arguments" branch are gone, so there are 7 tools. Tests that
  encoded the old rule were updated or removed in the same change; loader kind checks now use `describe_dataset`.
  Result: 0 `get_schema` calls, schemas 9219 → 8868 characters.
- **Still open:** unexplained 8–12 s latency in the first burst; the frontend should set its timeout to 55 s and show `Retry-After`;
  a model sometimes miscounts items in prose (it said "five columns" for six); `cached_tokens` appears irregularly.
Gates after the last change: 1026 unit (100% coverage), 166 integration, pre-commit clean. The student-facing report is
`Звіт_перевірки_agent-api.md` in the lab 9 folder.
