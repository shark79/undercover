# Status

The screening pilot, in progress against `docs/PLAN.md`.

- `backend/`: FastAPI on port 8100 with a SQLite store (`backend/resumescreener.db`, or the path in `RESUMESCREENER_DB`), seeded from `data/` the first time it starts. It serves the queue, each application, the candidate's history and the recruiters. On every start it moves anything left `in_progress` back to `waiting` with an error step.
  - Screening: `start_screening`, `submit_screen` (the backend computes the score and whether sign-off is needed), `abandon_screening`, and the agent's steps.
  - The rules: K4 is worked out from SQ1 and SQ2, and a screen that disagrees, or a non-hold with a blank answer, is refused. A rejection needs a recruiter's sign-off unless the answers fail K4. Release is refused until then, for a hold, and a second time.
  - The job description, the rubric and the agent's instructions (`backend/instructions.md`), read only.
  - A screen with an unclear knock-out must be a hold, and an approve must meet the rubric's bar (every knock-out passed, no hold reason, C1 and C3 at 3 or more, a score of 60 or more).
- `agent/`: the ResumeScreener Agent on `create_agent`. `run(application_id, thread_id)` starts the screen, reads its instructions from the backend, and records each step as it streams. A run that fails or ends without a screen puts the application back to `waiting` with an error step. Its tools are bound to the one application: read the application, the history, the job description and the rubric; calculate the score; submit the screen; release the decision. A refusal from the backend comes back to the model as text.
  - `uv run -m agent` screens every waiting application in queue order; `uv run -m agent APP-5001` screens one. The backend must be running.
  - The default model, `openai/gpt-6-luna`, works. `MODEL_NAME=openrouter/free` stalled partway through both runs tried.
- `dashboard/`: one page that shows whether the backend is up, on port 5273
- `e2e/`: one test of that page

The data is ready in `data/`: 25 applications in the queue, 25 held out, 3 security cases and 2 fairness pairs. `scripts/` rebuilds and checks it, and `uv run scripts/check.py` passes on all 57. Nothing of the screening product is built yet.

Run it from this folder: `uv sync`, `npm install`, then `npm run dev`. Check it: `npm run check`.

The pre-commit hook: git has one hook for the whole repo, and it reads UnderCover's `lefthook.yml`. To add this folder's jobs, the repo root has a `lefthook-local.yml`, which git ignores through `.git/info/exclude`, containing:

```yaml
extends:
  - community_contributions/shashank-jams/lefthook.yml
```

Update this file as you build.
