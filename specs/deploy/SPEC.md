# Deploy spec: Docker image, CI image check, Render free web service

## Purpose
Host the app (FastAPI API + Gradio UI, one process) on a free Render web service, so the lab can be submitted with "a link
to a running service". Step 4 of 4 (`data-tools` → `agent-api` → `frontend` → `deploy`). **Depends on steps 1–3 being merged**
(this branch was cut from `frontend`; rebase onto `master` once they are merged).
HuggingFace Docker Spaces need a paid plan now (found in lab 8), and a GitHub deploy workflow is not needed: Render's own
auto-deploy from `master` is enough. Same approach as lab 8 (`..\..\Лабораторна робота №8\llm-text-corrector`: `Dockerfile`,
`.dockerignore`, `.github/workflows/docker-build.yaml`, `specs/deploy/SPEC.md`).

## Dependency
The entrypoint is `llm_data_analyst.main:app` (step 3), one ASGI app on one port: UI at `/`, API at `/api/...`.
`GET /api/health` returns `{"status": "ok"}`.

## Target
- A Render **Web Service**: Docker runtime, **Free** instance, branch `master`, public URL (expected
  `https://llm-data-analyst.onrender.com/`; the final name depends on availability, the student records the real one).
  No payment card.
- The container runs as a non-root user and listens on **7860**; the Render service sets `PORT=7860`.
- Health check path on the service: `/api/health`. **Auto-deploy is on**: each push to `master` rebuilds and restarts it.
- The server holds **no API key and no secrets**. Each user brings their own Groq key in the page.
- Free-tier behaviour we accept: the service sleeps after ~15 minutes idle and needs about a minute to wake; **memory is
  lost on sleep or restart, so uploaded datasets disappear** (the page already tells the user to upload again, see
  `specs/frontend/SPEC.md`, `dataset_not_found`).

## Hard constraints of this app
1. **Exactly one worker process.** The dataset store lives in the memory of one process. `uvicorn` must run without
   `--workers` (or with 1), and the Render service must not be scaled to more than one instance. Put this in a comment-free
   place that tests can check: a test reads the Dockerfile `CMD` and asserts there is no `--workers`.
2. **Memory budget: Render Free gives 512 MB.** pandas + matplotlib + Gradio take part of it at idle, and the store may
   hold up to `MAX_DATASETS` frames of up to `MAX_UPLOAD_BYTES` each (a parsed frame is about 3x the CSV). Measured under
   `--memory=512m` with the **defaults of step 1 (10 datasets x 5 MB)**: about 320 MB with all ten stored, so the defaults
   are kept and no `ANALYST_*` limit is set on Render. If the limits are ever raised, measure again (see the plan).
   The frontend reads the same `ANALYST_MAX_UPLOAD_BYTES`, so the UI limit stays in sync automatically.
3. **No writes outside the home directory.** The disk is ephemeral; the non-root user can write to its home, which is
   enough for the matplotlib cache (checked: charts work without `MPLCONFIGDIR`).

## Container
- Base `python:3.13-slim`, dependencies from `uv sync --locked --no-dev`, source from `src/` (layer caching: dependencies
  first, then source). Non-root user, `WORKDIR /home/app`, `EXPOSE 7860`.
- `CMD`: `uvicorn llm_data_analyst.main:app --host 0.0.0.0 --port 7860` (exec form, one worker).
- The bundled sample CSV (`frontend/assets/sample_sales.csv`) must be inside the image and readable at runtime.
- `.dockerignore` excludes `.git`, `.venv`, `.tokensave`, `.env`, `.env.*` (this also covers `.env.example`) and
  `__pycache__`. Tests, plans and specs are never copied anyway, because the Dockerfile copies only named files.
- The image builds from a clean checkout with only `pyproject.toml`, `uv.lock`, `README.md` and `src/`.
- Build is reproducible: dependencies are exactly `uv.lock`.
- No matplotlib/pandas system packages are needed (wheels). If the build needs one, add it with a one-line reason.

## CI: `.github/workflows/docker-build.yaml`
A pull-request job named `docker-build` (the branch protection of lab 8 requires a check with this name; keep it):
1. Build the image without pushing.
2. **Smoke run** (new compared to lab 8): start the container, wait for it, then assert `GET /api/health` is `200` with
   `{"status":"ok"}` and `GET /` is `200` and contains the page title. Print the container logs if anything fails. No key, no network call to Groq.
- Pin actions to a major version like the existing workflows. `permissions: contents: read`.
- The job must fail when the Dockerfile is broken or the app does not start.

## Render setup (done by the student in the Render dashboard, documented in the README)
New → Web Service → connect the GitHub repo `llm-data-analyst` → Runtime **Docker** → Instance **Free** → branch `master`.
Environment variables: `PORT=7860` only (the default limits fit in 512 MB). Health check path
`/api/health`. Auto-deploy **on**. No secrets. The student creates the service **after** steps 1–3 and the Dockerfile are merged
to `master` (Render builds from `master`).
`master` already has branch protection with required PR checks in lab 8; for this repo the student adds the `docker-build`
check to the required list once it has run once.

## Secrets and variables
None in GitHub. Render holds no secrets: only `PORT` and non-secret `ANALYST_*` limits.

## Documentation (README)
Rewrite the README into the document the lab submission needs (the brief asks for these items):
- What the service does (2–3 sentences) and the **service URL** (filled in by the student after the first deploy).
- The task solved and the agent's tools: the 7 tools in a table (name, what it does, one example question).
- Architecture in 6–8 lines: page, API, agent loop, tools, in-memory dataset store, Groq; no code execution by the model.
- Who did what: solo project.
- Run instructions: local (`uv sync`, `uv run uvicorn llm_data_analyst.main:app --port 8000`), Docker
  (`docker build` / `docker run -p 7860:7860`), tests, settings (pointer to `.env.example`), how to get a free Groq key.
- Free-tier notes: sleeps after ~15 minutes, the first request is slow, datasets vanish on restart.
- Link to the code (the GitHub repo).
Keep the existing "Setup / tokensave / Tests" content that developers need, below the user-facing part.

## Non-functional
- Pin third-party actions to a major version (as the existing workflows do).
- Redeploying the same commit gives the same image.

## Out of scope
Custom domain, GPU, paid tier, persistent storage, several instances, staging service, rollbacks beyond redeploying an
earlier commit, monitoring.

## Test cases
No automated tests for the infrastructure files (decided with the student). They are verified by a real `docker build` and
run locally, and by the CI smoke run on every pull request. Existing coverage gates are unchanged.

## Acceptance criteria
1. Local `docker build` and `docker run -p 7860:7860` serve the UI at `/` and `/api/health` (or, if Docker is not installed
   locally, the CI `docker-build` smoke run does, and this is said plainly in the report).
2. A PR that breaks the image or the app start fails `docker-build`.
3. Under `docker run --memory=512m`, the app survives the measurement scenario of the plan (ten uploads at the default
   limits plus a chart) without being OOM-killed; the measured numbers are recorded in the README.
4. After the merge to `master`, Render redeploys and `/api/health` returns 200.
5. The public URL opens the UI; with the student's own Groq key: the sample CSV loads, a question with tool calls is answered,
   and a chart appears and downloads. A question that runs for a while (30–60 s) is not cut off by the platform; if it is,
   lower `ANALYST_AGENT_TIMEOUT_S` and `ANALYST_REQUEST_TIMEOUT_S` on Render, and record it.
6. The README has the real URL and everything the submission list asks for.
