# Status

The screening pilot, in progress against `docs/PLAN.md`.

- `backend/`: FastAPI on port 8100 with a SQLite store (`backend/resumescreener.db`, or the path in `RESUMESCREENER_DB`), seeded from `data/` the first time it starts. It serves the queue, each application, the candidate's history and the recruiters. On every start it moves anything left `in_progress` back to `waiting` with an error step.
- `agent/`: the entry point `run(application_id, thread_id)`, with one tool that calls the health route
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
