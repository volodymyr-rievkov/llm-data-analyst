# Answer quality plan: answer language, split charts, true/false rates

Branch: `answer-quality` (cut from `master`). One branch, one PR at the end, built in 3 sessions (S1–S3).
Spec: `specs/answer-quality/SPEC.md` (the source of truth). Background: `specs/agent-api/SPEC.md`, `specs/data-tools/SPEC.md`.

## Where to work
In the repo folder, on branch `answer-quality`. The student switches to it before the session (`git switch answer-quality`)
when no other session is using the folder.
- At the start, check `git branch --show-current` is `answer-quality` and `git status` is clean; if not, stop and report.
- Never switch branches, never `git stash`, never push. Run `uv sync` first.
- The tokensave post-commit hooks may print an "os error 32" (file in use). That hook does not block the commit; ignore it.
  All pre-commit and commit-msg hooks must pass; never use `--no-verify` or `SKIP=`.

## Read first (every session)
1. `CLAUDE.md` (TDD, test conventions, quality gates, uv only, code style). It overrides anything here.
2. `specs/answer-quality/SPEC.md`, all of it. Texts in code blocks (prompts, descriptions, error messages, names) are
   exact: copy them, do not reword.
3. Only the source and test files named for your session below, and their test helpers: `tests/shared/scripted_llm.py`,
   `tests/shared/factories/*`, `tests/unit/mocks.py`, the nearest `conftest.py`.

## Rules
- **TDD.** For every unit: write the test, run it, see it fail for the right reason (not an import error you could have
  avoided), then the smallest code that passes. Record each failure reason for the session report.
- **Never lose or weaken a test.** Where the SPEC changes old behaviour (prompt order, `mean` kinds), update that test in
  the same commit and name it in the report. Every other existing test must pass unchanged.
- Small functions: ruff complexity ≤ 5, nesting ≤ 3. Comments ≤ 3 lines, no volatile values in them (point to the SPEC).
- Factories for data (`DataFrameFactory.build(...)`, `SettingsFactory.build(...)`), `mocker.patch.object` for patches,
  fixtures in the nearest `conftest.py`, reusable unit mocks in `tests/unit/mocks.py`. Reuse before adding.
- Conventional commits (`feature(scope): ...`, `test(scope): ...`, `docs(scope): ...`; scope ≥ 3 chars, subject 10–100
  chars, no final full stop, body ≥ 30 chars). Commit in small steps; every commit green.
- **Stop rule.** You implement; you do not design. If something is not decided in the SPEC, if the SPEC contradicts the
  code, or a library behaves differently from what the SPEC says, **stop and report** (what, where, the options you see).
  Do not choose, do not change the SPEC or this plan, do not add fields, files, settings or tools that are not listed.
- Do not call the real Groq API and do not read any `.env` file. Tests use fakes only.

---

## Session S1: true/false rates and prompt texts (SPEC C and A1)
Small and independent; warms up on the codebase.

### Step 1.1: `mean` on boolean columns
Files: `src/llm_data_analyst/backend/tools/grouping.py`, `tools/query_tools.py`;
tests `tests/unit/backend/tools/grouping_test.py`, `tests/unit/backend/tools/query_tools_test.py` (extend).
1. Tests first (SPEC "Test cases", "mean on boolean"): per group and overall value = percent of true (e.g.
   `[true, false, <empty>]` → `50.0`); empty cells ignored; only-empty group → empty value; column `pct_true_<metric>`;
   the clash suffix (`pct_true_x` already a group column → `pct_true_x_`); `sum` and `median` on boolean still refused;
   `mean` on text → `"'mean' needs a number or boolean column, but '<metric>' is a text column."`; `as_share=True` with
   `mean` still refused; the `aggregate` tool end to end returns the percent table. No existing test refuses `mean` on a
   boolean column; `test_sum_mean_median_need_a_number_metric` (text and date metrics) keeps passing because the new
   message still contains "number". Do not change it.
2. Code, keeping functions small:
   - `_METRIC_KINDS["mean"] = ("number", "boolean")`.
   - `_Plan` gets `percent: bool` (true when `agg == "mean"` and the metric column kind is `boolean`). `_make_plan` sets it;
     `_value_name` takes it into account (`pct_true_<metric>` instead of `mean_<metric>`).
   - In `_aggregate` (or a helper next to `_round`): when `plan.percent`, multiply by 100 and round to `_SHARE_DECIMALS`
     instead of `DECIMALS`.
   - `AggregateArgs.agg` description and `AGGREGATE.description`: the exact new texts from SPEC C.
3. Check how an empty value (`<NA>` of the `Float64` dtype that boolean `mean` returns) is printed by `format_table`. It must
   print the same way as other empty values. If it does not, **stop and report** (do not add a formatting rule yourself).
4. `tools/registry_test.py` may compare schemas or descriptions; update only what the new description text changes.

### Step 1.2: prompt texts and order
Files: `src/llm_data_analyst/backend/agent/prompts.py`; tests `tests/unit/backend/agent/prompts_test.py`.
1. Tests first: the exact order (seven rules, dataset block, `RULE_STYLE` last, joined by `"\n\n"`); the new `RULE_CHARTS`
   and `RULE_STYLE` are in the prompt (import the constants, never copy the sentences). The existing order test changes to
   the new order (SPEC change; name it in the report). The dataset-block tests stay as they are.
2. Code: new constant texts from SPEC A1; `_RULES` without `RULE_STYLE`; `build_system_prompt` returns
   `"\n\n".join([*_RULES, _dataset_block(rows, columns), RULE_STYLE])`.
3. `tests/unit/backend/agent/loop_test.py` builds the expected system message with `build_system_prompt`, so it follows
   automatically. Run the whole unit suite.

### S1 done when
`uv run pre-commit run --all-files`, `uv run pytest -m unit` and `uv run pytest -m integration` are green; 2 or more commits.

---

## Session S2: language check (SPEC A2–A6)

### Step 2.1: setting
Files: `backend/config.py`, `.env.example`, `tests/shared/factories/config.py`, `tests/unit/backend/config_test.py`.
1. Tests first: add `"answer_language_check": True` to `DEFAULTS` in `config_test.py` (the defaults test and the
   `.env.example` test then fail until the code and file are done; `NUMERIC_FIELDS` already skips bools); a new test for the
   env override `ANALYST_ANSWER_LANGUAGE_CHECK=false` → `False`.
2. Code: `answer_language_check: bool = True` in `Settings`; `.env.example`: a one-line note, then
   `# ANALYST_ANSWER_LANGUAGE_CHECK=True`; `SettingsFactory`: `answer_language_check = False` (SPEC A6 says why).

### Step 2.2: `GroqClient` without tools
Files: `backend/llm/groq.py`; tests `tests/unit/backend/llm/groq_test.py`.
1. Test first: `complete(messages, [], api_key=...)` → the sent JSON has no `"tools"` and no `"tool_choice"` key; all
   other fields as in the existing payload test (reuse its helpers and constants).
2. Code: in `_payload`, add `tools` and `tool_choice` only when `tools` is not empty. Nothing else changes.

### Step 2.3: tags
Files: `backend/delimiters.py`; tests `tests/unit/backend/delimiters_test.py`.
1. Tests first: the four new constants and `CHECK_TAGS`; `strip_tags(text, CHECK_TAGS)` removes them, also nested
   (`<ques<question>tion>`); `strip_tags(text)` with no second argument behaves as before (existing tests).
2. Code: SPEC A3.

### Step 2.4: `match_language`
Files: `backend/agent/language.py` (new); tests `tests/unit/backend/agent/language_test.py` (new).
1. Tests first, one per item of SPEC "Test cases" → "match_language". Use `ScriptedLLM` (it records `messages` and `tools`
   per call) and `AssistantTurnFactory` (`.text(...)`, `.calls(...)`). For the errors, script the exception
   (`ScriptedLLM([ProviderError()])`, etc.). Check logs with `caplog`: one WARNING, the class name in it, no word of the
   question or the answer.
2. Code: SPEC A4 exactly. Suggested helpers (each tiny): `_request_messages(question, answer)`, `_unwrap(text)` (step 5),
   `_digits(text)`, `_is_usable(text, answer)` (step 6). Constants at module level. Import the tags from `delimiters.py`.

### Step 2.5: wire it into `run_agent`
Files: `backend/agent/loop.py`; tests `tests/unit/backend/agent/loop_test.py`.
1. Tests first (SPEC "Test cases" → "run_agent"). The existing tests keep working because `SettingsFactory` turns the
   check off. New tests build `SettingsFactory.build(answer_language_check=True)` and script one extra `AssistantTurn` for
   the check. For "check times out", the check call must be slow: add a small reusable fake to `tests/unit/mocks.py`
   (e.g. an LLM that replays a script but sleeps before one given call; reuse `ScriptedLLM` by wrapping or subclassing it,
   do not copy it). Use small timeouts (`agent_timeout_s=0.2` with `llm_timeout_s=0.1`) so tests stay fast.
2. Code: SPEC A5. One deadline from `asyncio.get_running_loop().time()`; `asyncio.timeout_at(deadline)` around the loop
   (timeout → `AgentTimeoutError`, as today) and, in a separate helper, around `match_language` (timeout → keep the
   answer). Keep `run_agent` short: e.g. `_run` (unchanged loop), `_checked(result, ...)`. `loop.py` imports nothing from
   FastAPI.

### Step 2.6: integration
Files: `tests/integration/api_agent_test.py` (extend).
- One test: app settings with `answer_language_check=True`; the `fake_groq` fixture scripted with the agent replies (a tool
  call, then the answer) plus one check reply with different text; assert the API `answer` is the check reply, the last
  request to Groq has no `tools` key, and its user message contains `<question>` and `<answer>`.
- Run `uv run pytest -m integration --cov --cov-report=term-missing`; integration coverage must stay ≥ 95%.

### S2 done when
All three gates green (pre-commit, unit, integration); commits per step.

---

## Session S3: split charts (SPEC B) and docs

### Step 3.1: drawing
Files: `backend/charts/render.py`; tests `tests/unit/backend/charts/render_test.py`.
1. Tests first: `Labels` has `legend` with default `""` (existing calls unchanged); `render_grouped_bar` and `render_lines`
   return PNG bytes (signature check, reuse the helper the existing render tests use) for 1 series, for 8 series and with
   `NaN` values.
2. Code: SPEC B4. Reuse `_canvas`, `_name_categories`, `_to_png`. Colours: series `i` → `_CATEGORICAL[i]`. Legend: series
   names, title `labels.legend`, text colour `_INK`, no frame (like the pie legend). Grouped bars: total width 0.8 per
   category, bar `i` offset so the group is centred on the category position.

### Step 3.2: building the split series
Files: `backend/charts/series.py`; tests `tests/unit/backend/charts/series_test.py`.
1. Tests first: bar ordering by total (ties by `x` ascending), the `limit` cut and `hidden`, chronological keeps every `x`
   ascending, missing combination → `NaN`, names sorted as text, `table` in long format and plotted order, `format_cell` on
   categories and names.
2. Code: `SplitSeries` and `build_split_series` exactly as SPEC B4. Use pandas `pivot_table`-free code if it is simpler to
   read (e.g. `table.pivot(index=x, columns=series, values=value)` then `reindex`); keep functions small.

### Step 3.3: the `series` argument
Files: `backend/tools/chart_tool.py`; tests `tests/unit/backend/tools/chart_tool_test.py`.
1. Tests first (SPEC "Test cases" → "series"): every check of SPEC B2 with its exact message and in that order; bar and
   line with `series` (text lead, note, long table, summary, auto title, `Chart.id`, PNG); a Cyrillic series column;
   `chart_count` numbering. All existing chart tests must pass unchanged (no `series` → same output).
2. Code, small functions:
   - `ChartArgs.series` (SPEC B1). `_Request` gets `series: str | None` (resolved name), set in `_make_request`.
   - `_check_series(request)` runs the B2 checks (use `column_kind`; count distinct non-empty values with
     `rows[name].dropna().nunique()`); call it from `make_chart` before plotting.
   - `_plot_bar` / `_plot_line`: when `request.series` is set, call one shared `_plot_split(request, *, chronological)`;
     else the old path. `_plot_split` builds the long table with `aggregate_groups` (SPEC B3; the line date default
     `month` the same way `_group_table` does it, reuse that logic), then `build_split_series`, then the renderer.
   - `_describe` adds `" and <series>"`; `Labels.legend` = the series name (cleaned like `x`).

### Step 3.4: integration and docs
- `tests/integration/agent_tool_registry_test.py` (extend): SPEC "Integration" first bullet (boolean `mean` + split chart
  through `ScriptedLLM` and the real tools; numbers checked against the dataset factory's known values; one PNG back).
- `tests/integration/tool_registry_chart_renderer_test.py` (extend): one split bar and one split line through `execute`
  with real matplotlib; PNG signature and IHDR size like the existing tests.
- README: in "Backend data tools", one line each for `series` (bar/line) and `mean` on true/false columns; in "Agent and
  HTTP API", one line for the language check and `ANALYST_ANSWER_LANGUAGE_CHECK`. Compare `Settings` with `.env.example`.
- Coverage as in CI: `uv run pytest -m unit --cov --cov-report=term-missing` = 100%,
  `uv run pytest -m integration --cov --cov-report=term-missing` ≥ 95%. Never lower a threshold (stop and ask).

### S3 done when
All gates green; the full test suite passes; README and `.env.example` match `Settings`.

---

## Sessions (how this plan is run)
Three fresh Sonnet sessions, in order, in the repo folder, on branch `answer-quality`. Between sessions the student has the work
reviewed (Opus) and says "next". Each session reads "Read first", does only its steps, keeps all gates green, commits in small
steps and ends with the report below. Do not open a PR, do not push.

| Session | Steps | Delivers |
|---|---|---|
| S1 rates + prompt | 1.1, 1.2 | `mean` on boolean (`pct_true_*`), new tool texts, new `RULE_CHARTS`/`RULE_STYLE`, new prompt order |
| S2 language check | 2.1–2.6 | setting, `GroqClient` without tools, check tags, `agent/language.py`, `run_agent` wiring, integration test |
| S3 split charts + docs | 3.1–3.4 | `render_grouped_bar`/`render_lines`, `build_split_series`, `series` argument, integration tests, README, coverage |

**Starting prompt (paste into each session; replace N and the steps):**
> You are implementing session SN of `plans/answer-quality/PLAN.md` (steps: …) in this repo, on branch
> `answer-quality`. Check that branch is checked out and the tree is clean; do not switch branches, do not use git stash,
> do not push. Run `uv sync` first.
> Read `CLAUDE.md`, `specs/answer-quality/SPEC.md` and `plans/answer-quality/PLAN.md` fully, then only the files the plan names
> for your steps. You implement exactly what the SPEC and PLAN say; you do not design. Follow the Stop rule: if anything is
> undecided or contradictory, stop and report instead of choosing. Work test-first: for every unit, write the failing test,
> run it and see it fail for the right reason, then write the minimal code. Do not call the real Groq API and do not read any
> `.env` file. Do not touch steps outside your session. When done, run `uv run pre-commit run --all-files`,
> `uv run pytest -m unit` and `uv run pytest -m integration`, commit, and give the report from the plan's "Session report".

## Session report (end of every session)
List: files created/changed; tests added or changed and, for each group, that it was seen failing first (with the failure
reason); existing tests changed because the SPEC changed (name and reason); commands run and their results; anything you were
unsure about or stopped on; any deviation from the SPEC (there should be none).

## Verification (after S3, Opus and the student)
```
uv run pre-commit run --all-files
uv run pytest -m unit --cov --cov-report=term-missing
uv run pytest -m integration --cov --cov-report=term-missing
```
**Real-key run.** The key is read from the git-ignored root `.env` (`ANALYST_GROQ_API_KEY`) by a throwaway scratchpad script,
never printed, never committed. Re-run the 18 questions of the first live test and the 5 language questions, and compare with
the numbers in the student's report («Живе тестування», «Експеримент: як виправити мову відповіді»):
- every answer is in the language of its question (Q1 English, Q3 English, Q5 German);
- W3 ("порівняй хлопців і дівчат у кожній групі, побудуй діаграму") makes one split bar chart and describes only that chart;
- the return-rate question calls `aggregate` with `mean` on `is_returned` and the model does no division;
- tokens and time per question; expected extra ≈ 300–380 tokens and ≈ 0.7 s for the check.
Then the student opens the PR (template from `.github/pull_request_template.md`), and `gh pr checks <number> --watch` runs
until green. The **student merges**.

## Not in this plan (decide later, with numbers)
- Boolean `y` in charts (e.g. a bar chart of the return rate per region); now the model can only describe the rate.
- A product of two columns (`quantity × price`) as a metric; the first live test found the model correctly refuses it today.
- Frontend: show the `Retry-After` value on `rate_limited`, and the UI timeout must stay above `AGENT_TIMEOUT_S`.
- One free Groq key allows about 200K tokens a day (≈ 45 questions); the check adds about 8%.
