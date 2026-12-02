# LLM Data Analyst

An LLM agent that answers questions about an uploaded dataset by calling tools.

## Setup
```
uv sync
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
```

Optional, for the tokensave code index (local dev tooling only; `.claude/` and `.mcp.json` are gitignored):
```
tokensave init
tokensave install --local --agent claude
uv run pre-commit install -c .tokensave-hooks.yaml --hook-type post-commit --hook-type post-merge --hook-type post-rewrite --hook-type post-checkout
```

## Backend data tools
The agent never runs code the model writes. It can only call seven fixed tools on the uploaded table
(`src/llm_data_analyst/backend/`):

| Tool | What it answers |
|---|---|
| `preview_rows`, `describe_column` | What is in the file |
| `aggregate`, `find_rows` | Grouped numbers; the rows that match some filters |
| `find_outliers`, `correlation` | Unusual values; which number columns move together |
| `make_chart` | A bar, line, pie, histogram or scatter chart (PNG) |

- `make_chart` takes an optional `series` column for bar and line charts: one bar or line per value of a text or
  true/false column, at most 8 values.
- `aggregate` with `mean` on a true/false column gives the percent of true values (`pct_true_<column>`).
- `data/` reads a CSV (UTF-8 or cp1251, `,` `;` or tab, decimal commas) into typed columns and keeps datasets in memory.
- `tools/registry.py` has `tool_schemas()` (the JSON schemas the model sees, built from the argument models) and
  `execute()` (bad arguments come back as an `error:` text the model can fix; real bugs still raise).
- Cell values are untrusted: tool output wraps them in `<data>` tags and strips any tags found inside.
- Limits (`ANALYST_*`) are listed in `.env.example`. The design is in `specs/data-tools/SPEC.md`.

## Agent and HTTP API
A hand-written agent loop asks Groq (`openai/gpt-oss-120b`) which of the seven tools to call, runs them, and sends the
results back until the model answers. The user's Groq key comes with each request in the `X-Groq-Api-Key` header; the
server never stores or logs it. Settings (model, timeouts, step and history limits) are the `ANALYST_*` variables in
`.env.example`. After the answer, one extra model call returns it in the language of the question; switch it off with
`ANALYST_ANSWER_LANGUAGE_CHECK=false`. The design is in `specs/agent-api/SPEC.md` and `specs/answer-quality/SPEC.md`.

Run the web page and the API together (open http://127.0.0.1:8000):
```
uv run uvicorn llm_data_analyst.main:app --port 8000
```

Run only the API:
```
uv run uvicorn llm_data_analyst.backend.api.app:create_api --factory
```

Endpoints (replace `<your-groq-key>` with your own key; errors are always `{"code": "...", "detail": "..."}`):
```
# health
curl http://127.0.0.1:8000/api/health

# upload a CSV; the reply holds the dataset_id, the columns with their kinds and a preview
curl -F "file=@data.csv" http://127.0.0.1:8000/api/v1/datasets

# ask a question about the dataset; the reply holds the answer, the tool steps and the charts (base64 PNG)
curl -X POST http://127.0.0.1:8000/api/v1/datasets/<dataset_id>/messages   -H "X-Groq-Api-Key: <your-groq-key>" -H "Content-Type: application/json"   -d '{"messages": [{"role": "user", "content": "Total quantity per region?"}]}'
```

When Groq's rate limit is hit and the wait is too long to retry, the API answers `429 rate_limited` with a `Retry-After`
header (whole seconds) when Groq told us the wait. A short wait is retried once inside the request.

## Web page
A Gradio page (`src/llm_data_analyst/frontend/`) served by the same process as the API, at `/`. You paste your Groq key,
upload a CSV (or click "Load sample data") and chat with the agent. The sample is a synthetic sales table of 200 rows
with the columns `order_id`, `date`, `city`, `category`, `product`, `quantity`, `unit_price`, `discount`, `payment` and
`returned`. The key field is a password field; the key is sent with each question and never stored. The chat shows each
tool call collapsed, the answer, and every chart as an image with a download button (the file is named after the chart
title). Reloading the page clears the dataset and the chat. Settings: `ANALYST_BACKEND_URL` (unset = call the API in the
same process) and `ANALYST_REQUEST_TIMEOUT_S`, both in `.env.example`. The design is in `specs/frontend/SPEC.md`.

## Tests
```
uv run pytest -m unit
uv run pytest -m integration
```
CI needs unit coverage 100%, integration 95% and combined 100%.
