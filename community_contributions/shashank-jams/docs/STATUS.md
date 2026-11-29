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
- `dashboard/`: React, Vite and TypeScript on port 5273, with hash navigation. `api.ts` holds every fetch. The queue (counts by status, then a row per application id) and the application page (answers, resume, cover letter, links, earlier applications, and the screen with knock-outs, ratings, score and rationale). Candidate links are shown as links only for http and https URLs. Each application page also has a steps panel (polled every 2 seconds while the application is waiting or in progress, so a page opened before the agent starts sees the run), a sign-off panel for a rejection waiting for sign-off (recruiters who cannot sign off are shown but disabled, and the backend's refusal message is shown) and a release button, then the release time. `#/instructions` shows the agent's instructions, read only. The Vite proxy target is `BACKEND_PORT` (default 8100).
- `e2e/`: Playwright tests on their own backend (port 8110, database `e2e/test-results/e2e.db`, deleted at the start of each run) and dashboard (port 5283), so they never touch the dev servers or the real database
- `scripts/evaluate.py`: compares the stored screens with the recruiters' answer key in `data/evals/decisions.json` (decision, knock-outs, C1 and C3 within one point, score band; a check with no expected value is skipped). `--tiny` limits it to the 5 tiny cases. It is the only code that reads `data/evals/`. Needs the backend running.

## Results on the dev queue (default model, 2026-11-29)

All 25 applications screened: 9 approved and released, 2 rejected on K4 and released, 9 rejections waiting for sign-off, 5 holds.

- `uv run scripts/evaluate.py --tiny`: decision 5/5, knock-outs 5/5, C1 and C3 1/1, score band 1/1, overall 5/5.
- `uv run scripts/evaluate.py`: decision 24/25, knock-outs 22/25, C1 and C3 11/11, score band 10/10, overall 22/25. Misses: APP-5021, APP-5022 (knock-outs), APP-5023 (decision and knock-outs).

## Commands

From this folder: `uv sync`, `npm install`, then:

- `npm run dev`: the backend on 8100 and the dashboard on http://localhost:5273
- `uv run -m agent`: screen every waiting application, in queue order
- `uv run -m agent APP-5001`: screen one application
- `uv run scripts/evaluate.py --tiny` (or without `--tiny`): check the screens against the answer key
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
