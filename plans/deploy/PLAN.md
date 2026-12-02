# Deploy plan: Docker image, CI image check, Render free web service

Branch: `deploy` (cut from `frontend`; rebase onto `master` after steps 1–3 are merged).
Spec: `specs/deploy/SPEC.md`.

## Read first
1. `CLAUDE.md` (TDD where it applies, quality gates, uv-only, code style). It overrides anything here.
2. `specs/deploy/SPEC.md`, then lab 8's working versions to copy from (never import):
   `..\..\Лабораторна робота №8\llm-text-corrector\{Dockerfile,.dockerignore,.github\workflows\docker-build.yaml,README.md}`.
3. Verify with context7 / live docs: the Render Docker web service settings (port, health check, free-tier limits and
   request time limits), `astral-sh/uv` Docker usage, `docker/build-push-action` only if you choose it (a plain
   `docker build` is enough).

## Lab context (for a fresh agent)
Lab 9 of an NLP course: an LLM data-analyst agent. Steps 1–3 built the tools, the API and the Gradio page, merged to
`master`. This step packages the app and prepares it for Render. The student creates the Render service and submits the
lab; you never do either.

## Rules
Same as step 1 (`plans/data-tools/PLAN.md`, "Rules"), except: infrastructure files get **no unit tests** (decided with the
student, so no `pyyaml` either). They are verified by really building and running the image, and by the CI smoke run. Never put
a secret in any file. Commits: conventional, body >= 30 chars. Branch protection and merging are the student's.

## Step 1: Dockerfile and .dockerignore (done)
- Lab 8's Dockerfile with the module path `llm_data_analyst.main:app`, port 7860, one worker, a non-root user (no fixed uid:
  that was a HuggingFace rule, Render does not need it). Trimmed to what is needed: no `UV_LINK_MODE`, no `MPLCONFIGDIR`
  (charts work without it), short `.dockerignore` (`COPY` takes only named files, so tests/plans/specs never enter).
- Checked in a real container: sample CSV inside the image, charts render as the non-root user.

## Step 2: CI workflow (done)
`.github/workflows/docker-build.yaml`: job `docker-build`, build without push, start the container, `curl --retry-all-errors`
on `/api/health` (`--retry-connrefused` alone fails: the port answers before the app is ready), grep the title in `/`
(saved to a file first, `curl | grep -q` fails under `pipefail`), `docker logs app` on failure. No cleanup step: the runner is
thrown away. No new secrets or permissions.

## Step 3: measure the memory (done)
`docker run --memory=512m --memory-swap=512m` with the default limits. Wait until `/api/health` answers before the first
upload. Results: idle about 60-130 MB; a 5 MB CSV is about 15 MB as a frame; ten datasets about 320 MB (63%); charts add
little; no OOM kill. Rule: keep idle + datasets + a chart spike under about 80% of 512 MB (about 410 MB). The defaults pass,
so no `ANALYST_*` limit is set on Render. The real agent (Groq key) is not part of the measurement.

## Step 4: README (done)
Rewrite per the SPEC "Documentation". The tool table is written by hand from the registry (7 tools; the SPEC first said 8
by mistake). Leave the real URL as the marker `<SERVICE_URL>` until the student has deployed.

## Step 5: verify locally
```
uv run pre-commit run --all-files
uv run pytest -m unit --cov --cov-report=term-missing
uv run pytest -m integration --cov --cov-report=term-missing
docker build -t llm-data-analyst .
docker run --rm -p 7860:7860 llm-data-analyst     # then: curl localhost:7860/api/health ; open /
```
Never claim the Docker steps passed if Docker is not available here: say what was checked instead.

## Step 6: hand-over to the student (after the PR is merged)
Give the student a short click-by-click list (Ukrainian in chat, English in the README):
1. Render → New → Web Service → the GitHub repo → Runtime Docker, Instance Free, branch `master`.
2. Environment: `PORT=7860` only (default limits are kept). Health check path `/api/health`. Auto-deploy on.
3. Wait for the first deploy (the first build is slow), open the URL, `GET /api/health`.
4. Upload the sample, ask the example questions with their own Groq key, make a chart, download it.
5. Ask one slower question and check it is not cut off; adjust the timeouts on Render if it is.
6. Put the real URL into the README (a tiny follow-up commit/PR by the student or by you on request), add `docker-build` to the
   required checks of branch protection.
7. Submit: URL, repo link, and the README text. The student submits; never submit anything for them.

## Verification of the PR
`gh pr checks <number> --watch` until green (including `docker-build` with the smoke run). The **student merges**.

## Final report must state
Whether Docker was available locally and what was run or not; the memory
numbers (or that they are unmeasured); CI result; anything in the SPEC that changed and why.

## Definition of done
PR checks green, merge triggers a successful Render deploy, `/api/health` is 200, a real question with a chart works on the
public URL with the student's own key, the README has the URL, and the student has what they need to submit.
