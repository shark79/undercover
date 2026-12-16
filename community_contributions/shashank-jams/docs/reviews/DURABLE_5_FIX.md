# Code review: DURABLE Phase 5 fixes

**What I read:** the fix diff (`/private/tmp/claude-501/s/867049544944/scratchpad/durable_5_fix.diff`), `docs/reviews/DURABLE_5.md` including "What was done", all of `agent/service.py`, `agent/screener.py`, `agent/checkpoints.py`, `agent/tests/test_carry_on.py`, `conftest.py`, `backend/settings.py`, the agent lines and Known limits in `docs/STATUS.md`, and `.claude/agents/code-review-agent.md`. I ran nothing and did not open `data/evals/`. I took the caller's results as given: `npm run check` green, and both mutation checks.

## Critical

None.

## Important

None.

## Minor

**1. The fixed docstring still says the next run carries on a stopped screen run alone. It doesn't.** `agent/screener.py:117-119`
- The docstring says "a kill, or Ctrl-C on a screen alone, leaves the application in progress ... for the next run (or `uv run -m agent <id>`) to carry on."
- `carry_on_stopped` (`agent/main.py`) only takes an in-progress application whose `run_id` is the stopped run, or one with a decision. An unscreened screen run alone has `run_id = NULL`, so the next run leaves it alone. This is Decision 1, and its test is `test_an_application_started_alone_after_failing_in_a_run_is_left_alone`.
- `docs/STATUS.md` Known limits says the opposite of the docstring: "A stopped screen alone is carried on by `uv run -m agent <id>`, not by a run."
- **Fix:** "... for the next run to carry on if it was in a run, or `uv run -m agent <id>` if it was alone (a run only releases one that is already screened)."

**2. The second assertion in the startup-build test can't fail.** `agent/tests/test_carry_on.py:353-357` (`test_the_service_builds_its_checkpointer_once_before_any_request`)
- Both resumes go to waiting applications (APP-5001, APP-5002). Their `thread_id` is empty, so `resume_if_paused` short-circuits at `paused = thread_id and ...` (`agent/screener.py:187-191`) and never calls `checkpoints.checkpointer()`.
- The final `len(built) == 1` would hold even if the resume path built a new saver on every call, for example with `@cache` dropped.
- The first assertion, built once before any request, does carry the fix, as the caller's mutation check shows. Important 1 is still covered.
- **Fix:** resume a signed-off paused rejection in the test, so each resume reaches `get_state`. Or drop the two posts and the trailing assertion.

## Earlier findings (DURABLE_5)

- **Important 1** (two pools from a race on the first build): fixed.
  - `agent/service.py:22-26` builds the checkpointer in a FastAPI lifespan, before uvicorn serves a request. Two background tasks can no longer make the first call together.
  - The test pins it (with the gap in Minor 2).
  - The plan's service line says so (`PLAN_DURABLE.md:289`).
- **Minor 1** (two functions named `resume_after_sign_off`): fixed. The screener's function is `resume_if_paused` (`agent/screener.py:183`). A grep finds no stale callers. The backend keeps `resume_after_sign_off`.
- **Minor 2** (the default port written twice): fixed.
  - `service.py:51-55` takes the host and port only from `settings.agent_url()`, and exits on an address with no port.
  - The default is now written once, in `backend/settings.py:7`. The `8102` in `backend/tests/test_durable.py:13` is a test constant.
- **Minor 3** (no test of the failed-resume log): fixed.
  - `test_a_failed_resume_leaves_the_rejection_for_the_next_run` uses `caplog` on `uvicorn.error` at INFO and checks for the "could not be resumed" line.
  - The `Down` patch reaches `resume_if_paused` through the lifespan's fresh `Down()` and the graph's own call, so the failure really comes from the checkpointer.
- **Minor 4** (STATUS and docstring drift):
  - `.env` loading: fixed. `service.py` is listed.
  - Ctrl-C in a queue run: fixed, in both `STATUS.md` and the docstring.
  - The timing line: fixed. It is replaced by the true limit: without `DATABASE_URL`, the service can't see a thread the CLI paused.
  - The docstring rewrite added the new wording in Minor 1.
- **Process gap:** fixed. The Check line on lazily built process-wide resources is in `.claude/agents/code-review-agent.md:40`, word for word as proposed.

## Review questions (only the parts the fixes touch)

- **Is anything written twice?** The agent's address is now written once (`settings.py:7`). The function names are distinct.
- **Failure paths and their tests:**
  - A failed resume is now tested end to end: the 202, the log line, still `in_progress`, and released by the next run.
  - A failed checkpointer build at startup now stops the service from starting, where before it failed each resume. See Declined to judge.
- **Does anything act on more than it owns?** Unchanged by the fixes.

## Declined to judge

- **The service now fails to start when Supabase is unreachable** (the lifespan raises after the pool's wait times out), and `concurrently -k` then stops all of `npm run dev`. I didn't judge it a defect: the backend needs the same database at startup, and a clear failure at startup arguably beats a service that runs but can't resume. I didn't check psycopg_pool's timeout against its docs.
- **How Ctrl-C behaves in a queue run on Windows:** still platform-specific and Phase 6's Known limit, as in DURABLE_5.

## Process gaps

None. There are no Critical or Important findings.

## Verdict

**Ready to proceed.** Every DURABLE_5 finding is fixed, Important 1 among them, and the process gap is closed. The two Minors are a one-line docstring fix and a test assertion that can't fail. Fold them into Phase 6. They don't need another review.

## What was done

- Minor 1: the docstring says the next run carries on a stopped screen that was in a run, and `uv run -m agent <id>` one that was alone (a run only releases one already screened).
- Minor 2: the two posts and the trailing assertion are dropped; the test asserts the one build before any request.
