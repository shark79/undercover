# Status

The screening pilot is built, as `docs/PLAN.md` describes. Every criterion is met except the free model (below).

- `backend/`: FastAPI on port 8100 with a SQLite store (`backend/resumescreener.db`, or the path in `RESUMESCREENER_DB`), seeded from `data/` the first time it starts. To start the queue afresh, stop the backend and delete `backend/resumescreener.db`. It serves the queue, each application, the candidate's history and the recruiters. On every start it moves anything left `in_progress` back to `waiting` with an error step.
  - Screening: `start_screening`, `submit_screen` (the backend computes the score and whether sign-off is needed), `abandon_screening`, and the agent's steps.
  - The rules: K4 is worked out from SQ1 and SQ2, and a screen that disagrees, or a non-hold with a blank answer, is refused. A rejection needs a recruiter's sign-off unless the answers fail K4. Release is refused until then, for a hold, and a second time.
  - The job description, the rubric and the agent's instructions (`backend/instructions.md`), read only.
  - A screen with an unclear knock-out must be a hold, and an approve must meet the rubric's bar (every knock-out passed, no hold reason, C1 and C3 at 3 or more, a score of 60 or more).
- `agent/`: the ResumeScreener Agent on `create_agent`. `run(application_id, thread_id)` starts the screen, reads its instructions from the backend, and records each step as it streams. A run that fails or ends without a screen puts the application back to `waiting` with an error step. Its tools are bound to the one application: read the application, the history, the job description and the rubric; calculate the score; submit the screen; release the decision. A refusal from the backend comes back to the model as text.
  - `uv run -m agent` screens every waiting application in queue order; `uv run -m agent APP-5001` screens one. The backend must be running.
  - The default model, `openai/gpt-6-luna`, works. `MODEL_NAME=openrouter/free` stalled partway through both runs tried.
  - `MODEL_BASE_URL` (and `MODEL_API_KEY`) point the agent at any OpenAI-compatible server in place of OpenRouter, such as Ollama (`http://localhost:11434/v1`) or vLLM. The OpenRouter key only ever goes to OpenRouter.
- `dashboard/`: React, Vite and TypeScript on port 5273, with hash navigation. `api.ts` holds every fetch. The queue (counts by status, then a row per application id) and the application page (answers, resume, cover letter, links, earlier applications, and the screen with knock-outs, ratings, score and rationale). Candidate links are shown as links only for http and https URLs. Each application page also has a steps panel (polled every 2 seconds while the application is waiting or in progress, so a page opened before the agent starts sees the run), a sign-off panel for a rejection waiting for sign-off (recruiters who cannot sign off are shown but disabled, and the backend's refusal message is shown) and a release button, then the release time. `#/instructions` shows the agent's instructions, read only. The Vite proxy target is `BACKEND_PORT` (default 8100).
- `e2e/`: Playwright tests on their own backend (port 8110, database `e2e/test-results/e2e.db`, deleted at the start of each run) and dashboard (port 5283), so they never touch the dev servers or the real database
- `scripts/evaluate.py`: compares the stored screens with the recruiters' answer key in `data/evals/decisions.json` (decision, knock-outs, C1 and C3 within one point, score band; a check with no expected value is skipped). `--tiny` limits it to the 5 tiny cases. It is the only code that reads `data/evals/`. Needs the backend running.

## The harness build (in progress)

Building `docs/PLAN_HARNESS.md`. Done so far:

- Phase 1, the backend: runs with a to-do list and a summary (one run at a time, `cap` at least 1), sections of the rubric and the job description at `/api/sections/{id}` (such as `rubric-3`), `fail_screening` counting attempts (the second failure leaves an application `left_for_recruiter`), one ratings shape for `/api/score`, and the instructions in `backend/instructions/`. An existing `backend/resumescreener.db` must be deleted once, so it reseeds with the new columns.
- Phase 2, the screener (`agent/screener.py`): a fresh `create_agent` per application with six tools (`get_screening_input`, `get_candidate_history`, `read_sections`, `calculate_score`, `submit_screen`, `release_decision`), a step limit of 60, and `screen_application` as the one place that catches failures. Its report line comes from the backend's record. `agent/feedback.py` returns a failed call's exact error and an example, and ends the attempt on the same failure twice; `agent/forced.py` has the server force the screen's schema where it can. The model (`agent/models.py`) is `deepseek/deepseek-v4.1-flash` at low effort by default, with a 120-second timeout and 5 retries.
- Phase 3, the queue agent (`agent/main.py`, `run_queue`): tools `list_waiting_applications`, `write_todos` and `screen_application`; the cap, the missed check, and recovery before and after a run. `uv run -m agent`, `uv run -m agent --cap 5`, and `uv run -m agent APP-5001` (the screener alone, no run). `scripts/benchmark.py` screens through the same path and counts malformed calls and input tokens.

## Results on the dev queue (default model, 2026-11-29)

All 25 applications screened: 9 approved and released, 2 rejected on K4 and released, 9 rejections waiting for sign-off, 5 holds.

- `uv run scripts/evaluate.py --tiny`: decision 5/5, knock-outs 5/5, C1 and C3 1/1, score band 1/1, overall 5/5.
- `uv run scripts/evaluate.py`: decision 24/25, knock-outs 22/25, C1 and C3 11/11, score band 10/10, overall 22/25. Misses: APP-5021, APP-5022 (knock-outs), APP-5023 (decision and knock-outs).

## Model comparison (Week 1 Day 4 challenge, 2026-12-02)

`labs/week1day4challenges.ipynb` charts the pilot agent, unchanged, on six setups. The results are in `labs/results/`, one JSON file per setup. On Ollama the models need a 32k context, which the `qwen3.5:4b-32k` and `gemma4:e4b-32k` aliases give them; Ollama's default of 4096 tokens cuts off the rubric. The Runpod pods ran `vllm/vllm-openai:v0.34.0` on one RTX PRO 4500 Blackwell (32 GB, $0.72 an hour) and were deleted after each run.

| Setup | Every check right | Screened | Malformed tool calls | Seconds an application | Cost for the queue |
|---|---|---|---|---|---|
| qwen3.5:4b, Ollama | 4 / 25 | 12 | 176 of 347 (51%) | 190 | $0 |
| gemma4:e4b, Ollama | 8 / 25 | 17 | 43 of 147 (29%) | 86 | $0 |
| qwen3.5:4b, vLLM | 12 / 25 | 23 | 9 of 182 (5%) | 91 | $0.56 |
| gemma4:e4b, vLLM | 10 / 25 | 19 | 55 of 191 (29%) | 33 | $0.20 |
| Qwen3.6-35B-A3B 4-bit, vLLM | 19 / 25 | 25 | 4 of 168 (2%) | 35 | $0.24 |
| Gemma-4-26B-A4B 4-bit, vLLM | 7 / 25 | 11 | 413 of 533 (77%) | 63 | $0.35 |

What it shows, for the harness build:
- The serving stack matters as much as the model: the same qwen3.5:4b malformed half its tool calls on Ollama and 5% on vLLM.
- The agent's tool design trips small models. They send `knockouts` as a JSON string or drop the `screen` wrapper on `submit_screen`, and Gemma-4-26B sends `calculate_score` its ratings in `submit_screen`'s `{rating, evidence}` shape and repeats the refused call. Flatter tools, and one ratings shape for both, should help.

## Commands

From this folder: `uv sync`, `npm install`, then:

- `npm run dev`: the backend on 8100 and the dashboard on http://localhost:5273
- `uv run -m agent`: screen every waiting application, in queue order
- `uv run -m agent APP-5001`: screen one application
- `uv run scripts/evaluate.py --tiny` (or without `--tiny`): check the screens against the answer key
- `MODEL_BASE_URL=http://localhost:11434/v1 MODEL_NAME=qwen3.5:4b-32k uv run -m scripts.benchmark --label "qwen3.5:4b, Ollama" --where "This Mac"`: run the agent over the queue with one model on its own fresh database, scored against the answer key, into `labs/results/`. Add `--hourly-cost` and `--startup-seconds` for a rented GPU.
- `npm run check`: every check

## Known limits

- `MODEL_NAME=openrouter/free` stalled partway through both runs tried. The model timeout (120 seconds per read, one retry) doesn't catch a slow stream; restarting the backend puts a stuck application back to `waiting`.
- Each application is screened once; there is no re-screen and no recruiter review of a hold yet.
- The resume text isn't masked, so the dashboard and the agent see names and contact lines; the instructions tell the agent to ignore them.
- In a shell where a Node older than 22.12 comes first on PATH, vitest fails with `ERR_REQUIRE_ESM`. Use Node 26 (`.nvmrc`).

The data is ready in `data/`: 25 applications in the queue, 25 held out, 3 security cases and 2 fairness pairs. `scripts/` rebuilds and checks it, and `uv run scripts/check.py` passes on all 57. 

The pre-commit hook: git has one hook for the whole repo, and it reads UnderCover's `lefthook.yml`. To add this folder's jobs, the repo root has a `lefthook-local.yml`, which git ignores through `.git/info/exclude`, containing:

```yaml
extends:
  - community_contributions/shashank-jams/lefthook.yml
```

Update this file as you build.
