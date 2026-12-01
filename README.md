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
The agent never runs code the model writes. It can only call eight fixed tools on the uploaded table
(`src/llm_data_analyst/backend/`):

| Tool | What it answers |
|---|---|
| `get_schema`, `preview_rows`, `describe_column` | What is in the file |
| `aggregate`, `find_rows` | Grouped numbers; the rows that match some filters |
| `find_outliers`, `correlation` | Unusual values; which number columns move together |
| `make_chart` | A bar, line, pie, histogram or scatter chart (PNG) |

- `data/` reads a CSV (UTF-8 or cp1251, `,` `;` tab or `|`, decimal commas) into typed columns and keeps datasets in memory.
- `tools/registry.py` has `tool_schemas()` (the JSON schemas the model sees, built from the argument models) and
  `execute()` (bad arguments come back as an `error:` text the model can fix; real bugs still raise).
- Cell values are untrusted: tool output wraps them in `<data>` tags and strips any tags found inside.
- Limits (`ANALYST_*`) are listed in `.env.example`. The design is in `specs/data-tools/SPEC.md`.

## Tests
```
uv run pytest -m unit
uv run pytest -m integration
```
CI needs unit coverage 100%, integration 95% and combined 100%.
