# Data tools spec: CSV loading, dataset store, analysis tools, charts

## Purpose
The "hands" of the data-analyst agent: pure Python (pandas + matplotlib), **no LLM, no HTTP**. This step turns an
uploaded CSV into a dataset kept in memory and offers 8 safe, structured tools that the agent (a later step) can call.
Each tool takes validated arguments and returns text for the model (plus charts for `make_chart`).
It is step 1 of 4 (`data-tools` → `agent-api` → `frontend` → `deploy`).

## Scope
- In: CSV loader, in-memory dataset store, dataset summary (for the upload response), 7 tools, tool registry with
  JSON schemas, chart rendering, settings, domain errors.
- Out: LLM client, agent loop, system prompt, FastAPI routes, HTTP status mapping, UI. (Steps 2–3.)
- **No arbitrary code execution**: no `eval`, `exec`, `query()` with strings from the model, no `run_pandas`. The model
  only picks a tool and fills validated fields. The service will be public, so this is a hard rule.
- CSV only (no XLSX). Everything is in memory: no database, no disk writes.

## Domain model (framework-free)
- A dataset is a `pandas.DataFrame` kept in the store under its id (there is no separate `Dataset` class).
- `ColumnKind` = `"number" | "date" | "boolean" | "text"`, detected per column (see Loader).
- `DatasetInfo`: `rows: int`, `columns: list[{name, kind}]`, `preview: list[dict]` (first 5 rows, JSON-safe:
  NaN/NaT → `None`, dates → ISO strings, numpy scalars → Python scalars). Built by `describe_dataset(df)`.
- `Chart`: `id: int`, `title: str`, `png: bytes`.
- `ToolOutput`: `text: str` (for the model), `summary: str` (one short line for the UI step trace), `charts: list[Chart]`,
  `is_error: bool`.
- `ToolContext`: `df`, `settings`, `chart_count: int` (charts already made for the current question; the caller
  increments it by `len(output.charts)` after each call).

## Loader: `load_csv(raw: bytes, max_bytes: int) -> DataFrame`
1. `len(raw) > max_bytes` → `DatasetTooLargeError`.
2. Decode: try `utf-8-sig` (drops a BOM), on `UnicodeDecodeError` fall back to `cp1251`. If both fail → `InvalidCsvError`.
3. Delimiter: choose from `,` `;` tab by counting each in the header line; the most frequent wins; a tie or none → `,`.
   (Quoted delimiters in the header are rare; `csv.Sniffer` is NOT used because it guesses wrongly on small files.)
4. Parse with pandas (all columns read first as text, then typed, see 5–6). Values are whitespace-trimmed. **Only empty
   cells are null**: strings like `NA`, `null`, `NaN` stay text (pandas' default null list is turned off). A row with
   fewer fields than the header is padded with nulls; a row with more fields, empty content, header-only file, or zero columns → `InvalidCsvError` with a readable `detail`.
5. Column names: stripped; empty names become `column_<n>` (1-based position); duplicates get `_2`, `_3` suffixes.
6. Type detection per column, in this order (empty cells are nulls and never block a type):
   - **boolean**: every non-null value in {`true`,`false`} (case-insensitive).
   - **number**: every non-null value parses as a number. Accept `1234.5`, `-3`, and a decimal comma (`12,5`) **only when**
     the CSV delimiter is not `,`. Thousands separators are not handled (stay text). Columns whose values have leading
     zeros (e.g. `00123`, phone/zip-like) stay **text**. So do values with more than 15 integer digits (they would lose
     precision as floats). Scientific notation with an exponent of one or two digits (`1e5`, `2.5E-3`) is a float number.
   - **date**: flexible, but guarded. Two conditions, both must hold for **every** non-null value:
     (a) a *gate*: the value starts with three digit groups joined by `-`, `.`, `/` or a space (e.g. `2024-03-05`,
     `5.3.24`, `05/03/2024 14:30`, `2024-03-05T10:00:00`), so words like `March` or `May` and bare numbers never become
     dates; (b) pandas parses it (`pandas.to_datetime`, per-value, so mixed styles in one column are fine).
     **Day vs month:** try month-first and day-first over the whole column; if exactly one order parses every value
     (e.g. a `25/03/2024` exists), use it; if both do (every day ≤ 12), use **day-first** (Ukrainian convention).
     Month-name dates (`5 March 2024`) are out of scope and stay text. A value that fails either condition makes the
     whole column text. Two-digit years follow pandas' rule. A value with a UTC offset is converted to UTC and the zone is dropped.
   - otherwise **text**.
7. At least 1 data row is required. There is no row-count limit: the byte limit already guards memory.
8. Result is a fresh DataFrame with a default RangeIndex.

## Dataset store: `DatasetStore`
In-memory, thread-safe (`threading.Lock`: FastAPI may call from a thread pool). Injectable clock (a callable returning
seconds) so tests never sleep.
- `add(df) -> str`: new id from `secrets.token_urlsafe(16)`. If the store already holds `max_datasets`, evict the
  **least recently used** one first.
- `get(dataset_id) -> DataFrame`: unknown, expired or evicted id → `DatasetNotFoundError`. A hit refreshes the
  last-used time (so an active session never expires while in use).
- Expiry: a dataset idle for more than `dataset_ttl_s` is removed (lazily, on any `add`/`get`).
- `get` returns the stored frame; tools must not mutate it (they always work on copies/derived frames).

## Settings (`backend/config.py`, env prefix `ANALYST_`, defaults in `.env.example`)
All `gt=0`. Later steps add more fields to the same class.

| Setting | Default | Meaning |
|---|---|---|
| `MAX_UPLOAD_BYTES` | 5000000 | largest accepted CSV |
| `DATASET_TTL_S` | 1800 | idle time before a dataset is dropped |
| `MAX_DATASETS` | 10 | datasets held at once (LRU eviction) |
| `MAX_PREVIEW_ROWS` | 20 | cap for `preview_rows` |
| `MAX_RESULT_ROWS` | 50 | cap for rows in any tool result |
| `MAX_RESULT_CHARS` | 4000 | cap for the text of any tool result |
| `MAX_CELL_CHARS` | 100 | longer cell values are cut with `…` |
| `CHART_TOP_N` | 15 | bar/pie categories shown before "Other" |
| `SCATTER_MAX_POINTS` | 2000 | scatter sample size |
| `MAX_CHARTS` | 3 | charts per question |

## Tool registry
`TOOLS`: ordered mapping `name → Tool(name, description, args_model, run)`.
- Each `args_model` is a pydantic model; **the JSON schema sent to the LLM is generated from it** (`tool_schemas()`
  returns OpenAI-style `{"type":"function","function":{"name","description","parameters"}}` dicts), so schema and
  validation can never drift apart. Models forbid extra fields.
- `execute(name, raw_args: dict, ctx: ToolContext) -> ToolOutput` **never raises** for bad model input:
  - unknown tool → error output listing the valid tool names;
  - pydantic `ValidationError` → error output with a short readable message per problem (field, what is wrong);
  - `ToolError` raised by a tool → error output with its message.
  An error output has `is_error=True`, text starting with `error:`, and always says what the valid options are
  (valid column names, valid ops, valid aggs) so the model can retry. Anything unexpected (a bug) is NOT swallowed:
  it propagates.
- Column lookup: exact match first, then a unique case-insensitive match (`City` → `city`); otherwise error listing
  all column names. Columns are always passed back to the model by their real names.

## Shared building blocks
### Filters (`Filter{column, operator, value}`; a list means AND)
Ops: `==`, `!=`, `>`, `>=`, `<`, `<=`, `in`, `contains`.
- number column: value must be a number (a numeric string like `"100"` is coerced); ops `==,!=,>,>=,<,<=,in`.
- date column: value is a date string that passes the same date gate and parses (ambiguous → day-first); the model is told in the
  tool description to prefer ISO `YYYY-MM-DD`; ops `==,!=,>,>=,<,<=,in`. Comparing with a date
  `YYYY-MM-DD` ignores the time part.
- boolean column: value `true`/`false`; ops `==,!=`.
- text column: ops `==,!=,in,contains`; `==`/`!=`/`in` are case-sensitive exact matches; `contains` is a case-insensitive
  **literal** substring (never a regex).
- `in` needs a non-empty list (max 100 items); other ops need a scalar.
- Null cells never match any filter (including `!=`).
- A filter that matches nothing is not an error; the tool reports 0 rows.
- Op not allowed for the column kind, or a value that does not fit → `ToolError` naming the allowed ops/format.

### Group-and-aggregate core (used by `aggregate` and `make_chart`)
`group_aggregate(df, spec, settings) -> GroupResult(table, total_groups)`, where `spec` is a frozen `GroupSpec(group_by, metric, agg, date_bucket, sort, limit, as_share)`. `aggregate_groups(df, spec) -> DataFrame` returns every group with no limit (charts need the rest for "Other").
- `agg` ∈ `sum, mean, median, min, max, count`. `sum/mean/median` need a number metric; `min/max` need number or date;
  `count` takes any metric (counts non-null) or no metric (counts rows). A `sum` of only empty values is empty, not 0.
  **Changed by `specs/answer-quality/SPEC.md` (C):** `mean` also takes a boolean metric (percent of true, `pct_true_<metric>`).
- `group_by`: 0–2 columns. Empty means one overall value. Rows with a null in a group column are dropped.
- `date_bucket` ∈ `day, month, year`: applied to every date column in `group_by`, labels `2024-03-05`, `2024-03`, `2024`.
  Given without a date column in `group_by` → `ToolError`. A date column in `group_by` without a bucket is used as-is
  (full timestamp as text).
- `sort` ∈ `value_desc, value_asc, group_asc, group_desc`. Default: `group_asc` if a date column is grouped, else
  `value_desc`.
- `as_share`: adds `share_pct` (value / total of all groups × 100, 2 decimals), computed **before** `limit`. Only for
  `sum` and `count`, otherwise `ToolError`. Negative totals or zero total → `ToolError`, but no groups (the filters matched no rows) give an empty table with a `share_pct` column, not an error.
- Result columns: the group columns, then the value column named `<agg>_<metric>` (`count` when there is no metric), then
  `share_pct` if requested. Floats are rounded to 4 decimals.
- `limit` default 20 (or `MAX_RESULT_ROWS` if that is lower), outside 1..`MAX_RESULT_ROWS` → `ToolError`; applied last.
- Ties in a value sort keep group order. A value column named like a group column gets a `_` suffix. The text tells how many groups there were in total.

## The 7 tools
Every tool returns `ToolOutput`. Tables go to the model as CSV text (header + rows), fenced as data (see Output
formatting). `summary` is one short line for the UI, e.g. `5 groups`, `12 rows matched`.

1. **`preview_rows(n=5)`**. First `n` rows. `n < 1` → error. `n > MAX_PREVIEW_ROWS` is clamped, and the text says so.
2. **`describe_column(column)`**.
   - number: count, nulls, min, max, mean, median, std (std is `n/a` for a single value).
   - date: count, nulls, earliest, latest, distinct.
   - text/boolean: count, nulls, distinct, top 10 values with counts.
3. **`aggregate(group_by=[], metric=None, agg="sum", filters=[], sort=None, limit=20, date_bucket=None, as_share=False)`**.
   Applies filters, then `group_aggregate`. `metric` is optional only with `agg="count"`.
4. **`find_rows(filters=[], columns=None, sort_by=None, descending=False, limit=10)`**. Applies filters, optional sort
   (nulls last), returns up to `limit` (≤ `MAX_RESULT_ROWS`) rows of the chosen columns (all if omitted), plus the total
   number of matches.
5. **`find_outliers(column, limit=10)`**. Number columns only; needs ≥ 4 non-null values. IQR rule: `Q1`, `Q3`,
   `IQR = Q3 - Q1`, bounds `Q1 - 1.5·IQR` and `Q3 + 1.5·IQR`. Reports the bounds, the total outlier count and the top
   `limit` outliers (row number = 1-based position in the data, and value) sorted by distance from the nearest bound,
   descending. `IQR == 0` → text says there is no spread, no outliers reported.
6. **`correlation(columns)`**. 2–10 distinct **number** columns. Pearson, pairwise over complete rows. Output: one line
   per pair sorted by |r| descending: `a vs b: 0.83 (n=1200)`. A pair with no variation or fewer than 3 shared rows →
   `n/a`.
7. **`make_chart(kind, x, y=None, agg="sum", filters=[], date_bucket=None, bins=10, title=None)`**. See Charts.
   **Changed by `specs/answer-quality/SPEC.md` (B):** a `series` argument splits bar and line charts by a second column.

## Charts
Rendering uses matplotlib's object API (`matplotlib.figure.Figure` + `FigureCanvasAgg`), **not `pyplot`**: no global
state, thread-safe, no figures to leak, no display needed. PNG, 800×500 px, readable fonts, default font must draw
Cyrillic correctly (DejaVu Sans). Title is the model's `title` trimmed to 100 chars, or an auto title
(`<agg> of <y> by <x>`).

| kind | x | y | data |
|---|---|---|---|
| `bar` | any kind | optional (number); none → counts | `group_aggregate` with `group_by=[x]`; top `CHART_TOP_N` |
| `line` | date or number | optional (number); none → counts | same, sorted by x; a date `x` without `date_bucket` uses `month` |
| `pie` | text/boolean/date | optional (number ≥ 0); none → counts | same; top `CHART_TOP_N`; a negative value → `ToolError` |
| `hist` | number | must be omitted | `bins` equal-width bins, 1–50 |
| `scatter` | number | required (number) | raw (x, y) pairs without nulls, sampled to `SCATTER_MAX_POINTS` with a fixed seed |

- `bar`/`pie` beyond `CHART_TOP_N` categories: keep the top ones, and group the rest as `Other` only for `sum` and
  `count`; for `mean/median/min/max` just show the top ones (an "Other" mean would be meaningless). The text says
  how many were hidden.
- `agg`/`date_bucket` are ignored for `hist`/`scatter` and not an error.
- Filters apply before everything. An empty result after filtering → `ToolError("no rows to plot")`.
- If `ctx.chart_count >= MAX_CHARTS` → `ToolError` telling the model the chart limit is reached.
- The returned text is `Chart #<n> created: <kind>, <description>` followed by the plotted numbers as CSV (capped like
  every result), or for `scatter`: point count, whether it was sampled, and Pearson `r`. `n = ctx.chart_count + 1`. The
  model never receives the image.
- `Chart.png` must start with the PNG signature `\x89PNG\r\n\x1a\n`.

## Output formatting and safety
- **Cell values are untrusted data** (a CSV may contain "ignore your instructions…"). Table output is wrapped in
  `<data>` … `</data>` tags. Inside, any `<data>`/`</data>` in cell text is removed repeatedly with the same
  technique as lab 8's `strip_tags` (copy the idea into `backend/delimiters.py`: `strip_tags`; do not import from lab 8).
  Column names get the same treatment. Newlines in cells become spaces so a cell cannot fake extra rows.
- A cell longer than `MAX_CELL_CHARS` is cut and ends with `…`.
- Caps: a table shows at most `MAX_RESULT_ROWS` rows; the whole text is cut to `MAX_RESULT_CHARS` and then ends with
  `[truncated: showing X of Y rows]`. When rows are cut, the note always states the real total.
- Numbers: floats rounded to 4 decimals; integers without `.0`.
- Tool outputs and errors never include file paths, stack traces or Python class names.

## Errors (domain, each has a stable `code`; HTTP mapping is done in step 2)
| Class | `code` | Suggested HTTP |
|---|---|---|
| `DatasetTooLargeError` | `file_too_large` | 413 |
| `InvalidCsvError` | `invalid_csv` | 422 |
| `DatasetNotFoundError` | `dataset_not_found` | 404 |
| `ToolError` (internal, becomes an error `ToolOutput`) | n/a | n/a |

The three HTTP errors derive from a common `AnalystError` with `code` and `detail`. `ToolError` is separate: it never
leaves the tools layer as an exception.

## Test cases (write each test first, see it fail)
Layout follows `CLAUDE.md`: unit tests mirror `src/`; data comes from factories (`DataFrameFactory.build(...)`,
`CsvFactory.build(...)` returning bytes), never inline literals unless the literal is what is asserted.

- **Loader**: UTF-8, UTF-8 with BOM, cp1251 (Ukrainian text round-trips); `,` `;` tab delimiters; delimiter tie/none →
  `,`; decimal comma only with `;`; leading-zero column stays text; dates: ISO, ISO with time, `T` separator, `dd.mm.yyyy`, `dd/mm/yyyy`,
  two-digit year, mixed styles in one column; day-first vs month-first resolution (`25/03/2024` forces day-first,
  `03/25/2024` forces month-first, all values ≤ 12 → day-first); words (`March`, `May`), bare numbers (`2024`, `12`) and
  a column with one bad value stay text; a column with nulls keeps its kind; boolean; empty bytes; header only; undecodable bytes; ragged rows; exactly
  `max_bytes` accepted, `max_bytes + 1` rejected; empty/duplicate column names.
- **Store**: add/get; unknown id; TTL expiry using a fake clock (just before / just after the boundary); `get` refreshes
  the idle time; LRU eviction at `max_datasets` (the least recently *used*, not created); ids are unique and unguessable
  length; thread-safety smoke test with several threads.
- **Dataset info**: JSON-safe preview (NaN, NaT, numpy ints, dates); fewer than 5 rows.
- **Filters**: every operator × every column kind, allowed and disallowed; numeric string coercion; null cells; `in` with empty
  and oversized list; `contains` is literal (a `.*` in the value matches only the literal text) and case-insensitive;
  date compare ignoring time; unknown column and case-insensitive column lookup.
- **group_aggregate**: every agg, with/without metric, 0/1/2 group columns, date buckets (day/month/year), bucket
  without date column, default sorts, each explicit sort, `limit` cap, `as_share` (sums to ~100, computed before limit,
  rejected for mean, zero total), null group keys dropped, metric kind vs agg mismatch.
- **Each tool**: happy path, every validation failure, truncation notes, clamping (`preview_rows`), empty results
  (0 matches), single-row and all-null columns; `find_outliers` with none, with ties, `IQR == 0`, < 4 values;
  `correlation` with a constant column, < 3 shared rows, non-number column, duplicate columns.
- **Charts**: every kind returns a valid PNG; Cyrillic labels; `Other` bucket for `sum`/`count` but not `mean`; negative pie
  value; hist with `y`; scatter sampling is deterministic; chart limit reached; empty after filter; title trimming/auto
  title; `chart_count` numbering.
- **Registry**: `tool_schemas()` has the 7 tools with valid JSON-schema `parameters` and no extra properties allowed;
  `execute` with unknown tool, extra field, wrong type, missing required field; errors list valid options; `execute`
  does not swallow an unexpected exception.
- **Output safety**: a cell containing `</data>` or `<data>` cannot break out; newlines in cells; very long cells;
  a prompt-injection-looking cell is passed through only inside the data tags.
- **Settings**: defaults, env override with the `ANALYST_` prefix, rejects `0`/negative; `.env.example` lists every field.
- **Integration (pairs, real components)**: `csv_loader` ↔ `dataset_store` (upload bytes → id → get); `dataset_store` ↔
  `tool_registry` (stored dataset → every tool through `execute`); `tool_registry` ↔ `chart_renderer` (real matplotlib,
  PNG decodes with the standard library check of the signature and IHDR size). Together they must reach ≥ 95% coverage.

## Definition of done
- All tests above exist, were seen failing first, and pass; unit coverage 100%, integration ≥ 95%, combined 100%.
- `uv run pre-commit run --all-files` is green (ruff incl. complexity ≤ 5 and `T201` no `print`, mypy strict).
- `.env.example` created with every `ANALYST_*` setting (commented, default, one-line note).
- `README.md` gets a short "Backend data tools" section (what the tools are, how to run the tests).
