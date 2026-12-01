# Data tools plan: CSV loading, dataset store, analysis tools, charts

Branch: `data-tools` (from `master`). Spec: `specs/data-tools/SPEC.md`.

## Read first
1. `CLAUDE.md` (TDD, test conventions, quality gates, uv-only, code style). It overrides anything here.
2. `specs/data-tools/SPEC.md`: the source of truth for behavior. If you must change a behavior, change the SPEC in
   the same commit and say so.
3. Verify library APIs with context7 before using them (pandas, matplotlib, pydantic, pydantic-settings, pytest-mock).
   Don't rely on memory. Note: recent pandas defaults to a dedicated `str` dtype for text, so type checks must use
   `pandas.api.types` helpers, never `dtype == object`.

## Lab context (for a fresh agent)
Lab 9 of an NLP course: an LLM agent that answers questions about an uploaded CSV by calling tools. This is step 1 of 4
(`data-tools` → `agent-api` → `frontend` → `deploy`). Here we build only the tools and the data layer: **no LLM, no HTTP**.
Overall decisions are in the project plan summary in `..\CONTEXT.md` (outside this repo). The sibling project
`..\..\Лабораторна робота №8\llm-text-corrector` has the same layout and style; **read it for conventions, copy ideas,
never import from it**.

## Rules
- TDD for every unit: write the failing test, **run it and see it fail for the right reason**, write the minimal code,
  go green, refactor. Commit in small steps.
- Unit tests mirror `src/` under `tests/unit/` (`<module>_test.py`); integration tests cover **pairs** under
  `tests/integration/`, named after the pair. Markers come from `tests/conftest.py`, never add marks by hand.
- Data comes from factories (`tests/shared/factories/`, `XFactory.build(...)`); patches use `mocker.patch.object`;
  fixtures live in the nearest `conftest.py`; `*_test.py` files hold only tests.
- Ruff here is strict: **cyclomatic complexity ≤ 5, nesting ≤ 3, no `print`, full annotations, `S`/`PD` rules**. Write many
  small functions (one rule per function) instead of long branches. Don't silence rules with `noqa` unless unavoidable.
- Never lose or weaken a test to get green. Reuse before adding. Comments ≤ 3 lines.
- Commit messages: `<type>(<scope>): <subject>`, type in `ci|docs|feature|fix|refactor|revert|test`, scope ≥ 3 chars,
  subject 10–100 chars with no trailing dot, blank line, then a body of ≥ 30 chars (lines ≤ 120).
- Use `uv` only (`uv add`, `uv run`). Never pip.

## Target layout
```
src/llm_data_analyst/backend/
  __init__.py
  config.py                 Settings (ANALYST_*), get_settings()
  delimiters.py             DATA_OPEN/DATA_CLOSE, strip_tags()
  domain/{__init__,errors,models}.py
  data/{__init__,kinds,loader,store,summary}.py
  tools/{__init__,registry,columns,filters,grouping,formatting}.py
  tools/{inspect_tools,query_tools,stats_tools,chart_tool}.py
  charts/{__init__,render}.py
tests/{conftest.py, shared/factories/{frames,config}.py, unit/..., integration/...}
.env.example
```
Module guide: `kinds.py` = column kind detection (`ColumnKind`, the date gate regex + day/month order resolution, number/boolean parsing; used by the
loader and the tools). `columns.py` = column lookup. `formatting.py` = table → capped, fenced text. `grouping.py` =
`group_aggregate`. `render.py` = pure PNG drawing from already-computed data (knows nothing about pandas filters).

## Step 0: tooling (own commit)
- `uv add pandas matplotlib pydantic pydantic-settings`; `uv add --dev pandas-stubs pytest-mock`. (matplotlib ships types.)
  Keep `uv.lock` committed (CI uses `--locked`). Add the `mypy` override only if a library truly lacks stubs.
- `tests/conftest.py` marks tests by directory (copy lab 8's), plus `tests/__init__.py`, `tests/unit/__init__.py`,
  `tests/integration/__init__.py`, `tests/shared/__init__.py`, `tests/shared/factories/__init__.py`.
- Set matplotlib's backend to Agg only inside the renderer (object API, no `pyplot`), so importing the package has no
  side effects. Verify the CI runner needs no extra system packages (it should not for Agg).
- Check `uv run pre-commit run --all-files` and `uv run pytest` are green on the empty skeleton before going on.

## Step 1: domain + settings
- Tests: each domain error has the stable `code`, a safe default `detail`, common base `AnalystError`; models are
  frozen/validated (`DatasetInfo`, `Chart`, `ToolOutput`, `ToolContext`, `ColumnInfo`). Settings: defaults, env override
  with the `ANALYST_` prefix, rejection of `0`/negative values, `.env` ignored when absent.
- Code: `domain/errors.py`, `domain/models.py`, `config.py` (copy the lab 8 pattern: `BaseSettings`, `frozen=True`,
  `@lru_cache get_settings()`). Test factory: `SettingsFactory` in `tests/shared/factories/config.py`.
- Create `.env.example` now with every setting (commented, default, one-line note). Add a test that every `Settings`
  field appears in `.env.example` (keeps the CLAUDE.md rule enforced forever).

## Step 2: kinds + loader
- Tests first, see SPEC "Loader" cases. Build `CsvFactory.build(...)` (bytes; options: delimiter, encoding, BOM, rows,
  date format, decimal comma) in `tests/shared/factories/frames.py`.
- Code order: `kinds.py` (`detect_kind(series_of_text)` with small helpers `_is_bool`, `_is_number`, `_parse_dates`) →
  `loader.py` (`_decode`, `_pick_delimiter`, `_read_table`, `_clean_names`, `_apply_kinds`, then `load_csv`).
- Typing: after detection convert columns to real dtypes (`float64`/`Int64`, `datetime64`, `boolean`, text). Keep nulls
  as pandas NA/NaT.

## Step 3: store + summary
- Tests: SPEC "Store" and "Dataset info" cases. Fake clock fixture in `tests/unit/conftest.py` (a small class with
  `now` and `advance(seconds)`); never `time.sleep`.
- Code: `store.py` (`OrderedDict` for LRU, `threading.Lock`, injectable `clock: Callable[[], float]` defaulting to
  `time.monotonic`), `summary.py` (`describe_dataset`, JSON-safe conversion helper).

## Step 4: delimiters + formatting
- Tests: tag stripping (nested, repeated, case-sensitive as lab 8), cell cleaning (newlines, long cells, tags in cells and
  in column names), float/int formatting, row cap, char cap, the `[truncated: showing X of Y rows]` note with real total,
  empty table text.
- Code: `delimiters.py` (idea from lab 8's `delimiters.py`), `tools/formatting.py`: `format_table(df, settings, total=None)
  -> str` and `cap_text(text, settings)`.

## Step 5: columns + filters
- Tests: column lookup (exact, unique case-insensitive, ambiguous case-insensitive match → error listing both, unknown →
  error listing all). Filters: SPEC "Filters" list, one parametrized test per kind × op.
- Code: `columns.py` (`resolve_column`), `filters.py` (`Filter` pydantic model, `apply_filters(df, filters)`). Build a
  boolean mask per filter, combine with `&`, never `DataFrame.query` or `eval`.

## Step 6: grouping core
- Tests: SPEC "group_aggregate" list. Use small hand-checkable frames from the factory (5–10 rows) so expected numbers can be
  computed by hand in the test.
- Code: `grouping.py`: `group_aggregate(...)` split into `_validate`, `_bucket_dates`, `_aggregate`, `_add_share`, `_sort`,
  `_limit`. Keep the "total groups before limit" count in the returned value (a small result dataclass) so tools can say
  "showing 20 of 134 groups".

## Step 7: the tools (one small module each group)
Order: `inspect_tools` (get_schema, preview_rows, describe_column) → `query_tools` (aggregate, find_rows) → `stats_tools`
(find_outliers, correlation). For each tool: args pydantic model (field descriptions are shown to the LLM, so write them as
instructions, e.g. "Column to sum. Must be a number column"), a `run(ctx, args) -> ToolOutput`, tests for the SPEC cases.
Tool `description` strings tell the model *when* to use the tool in one or two sentences.

## Step 8: charts
- Tests: `render.py` draws each kind from plain data (lists/arrays) and returns PNG bytes (assert signature + decoded
  width/height from IHDR); Cyrillic labels do not raise or warn about missing glyphs (turn warnings into errors in that
  test). Then `chart_tool.py`: data preparation per kind, `Other` bucket rules, sampling determinism (seeded), limit and
  empty-data errors, numbering from `ctx.chart_count`.
- Code: `charts/render.py` (`Figure` + `FigureCanvasAgg`, one small function per kind), `tools/chart_tool.py`.

## Step 9: registry
- Tests: SPEC "Registry" list. A test asserts `tool_schemas()` names equal the 8 expected names and that every schema is
  valid JSON (round-trips through `json.dumps`) with `additionalProperties: false`.
- Code: `registry.py`: `Tool` dataclass, `TOOLS`, `tool_schemas()`, `execute()` (catch `ValidationError` and `ToolError`
  only; format pydantic errors into short readable lines).

## Step 10: integration tests (pairs)
- `tests/integration/csv_loader_dataset_store_test.py`, `dataset_store_tool_registry_test.py` (every tool through
  `execute` on a stored dataset, plus a CSV with Ukrainian text and `;` delimiter end to end),
  `tool_registry_chart_renderer_test.py` (real matplotlib).
- Check coverage the way CI does: `uv run pytest -m unit --cov --cov-report=term-missing` must be 100%, and
  `uv run pytest -m integration --cov --cov-report=term-missing` must be ≥ 95%. If integration falls short, add
  integration cases for the missed lines; never lower a threshold (stop and ask).

## Step 11: docs and wrap-up
- README: short "Backend data tools" section. `.env.example` re-checked against `Settings`.
- Update `plans/`/`specs/` only if behavior changed during the work (and say so in the PR).

## Verification
```
uv run pre-commit run --all-files
uv run pytest -m unit --cov --cov-report=term-missing
uv run pytest -m integration --cov --cov-report=term-missing
```
Then a manual smoke script run through `uv run` (in the scratchpad, not committed): load a small CSV with `;` and
Ukrainian text, store it, call each of the 8 tools via `execute`, save one chart PNG, open it and look at it.
After the PR is opened by the student: `gh pr checks <number> --watch` until green. The **student merges**.

## Final report must state
Which tests were added or changed, that each was seen failing first, the coverage numbers, and anything in the SPEC
that was changed (with why).
