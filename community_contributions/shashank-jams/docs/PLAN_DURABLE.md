# Plan: rejections that wait, and work that survives a restart

From `docs/DURABLE.md`. Revised after two plan reviews, `docs/reviews/DURABLE_PLAN.md` and `docs/reviews/DURABLE_PLAN_2.md`: every Important finding is fixed below, and every Minor one except the one-query-per-application list.

SIDENOTE: For consistency with the course, please read the course's `labs/week2day3.ipynb` at the root of the repo and build the solution in the same style as the lab. Where the lab and this brief differ, follow the brief.

## What this build does

Today the screener runs on `create_agent`, and its work lives only in memory. If the process stops, the work is lost. When the agent rejects an application that needs a sign-off, it stops for good, and a recruiter releases the rejection by hand.

This build does four things:

- It traces each application's work in Langfuse.
- It moves the records to Supabase.
- It rebuilds the screener as a hand-written LangGraph graph that saves its state in Supabase after every step, the way the lab's claim graph does.
- It adds a small agent service.

When a rejection needs a sign-off, the graph pauses with `interrupt()`. The recruiter's sign-off on the dashboard reaches the agent service, which resumes the paused thread, and the graph releases the rejection. If the agent stops partway through an application, the next run carries on from the last saved step, with the same attempt and the same months count.

## Why this design

- **The graph takes the lab's shape:** state, nodes and conditional edges. There are five nodes: `agent`, `tools`, `route`, `sign_off` and `release`.
  - The `agent` node calls the model, and forces the screen where the server can, as `agent/forced.py` does today.
  - The `tools` node is LangGraph's `ToolNode`, as in the lab. It injects each tool's `ToolRuntime`, and its `wrap_tool_call` does the feedback that `agent/feedback.py`'s middleware does today and records each result as a step.
  - Releasing gets a node of its own, as paying does in the lab. LangGraph reruns an interrupted node from the top, so nothing that writes may sit before `interrupt()`.
- **The backend decides where the graph goes next; the graph only reads it.** The `after_tools` edge only checks the saved messages: after a `submit_screen` call that succeeded it goes to the `route` node, which reads the application and returns `Command(goto=...)`. (Built first as a read in the edge, a failed read left the tools step saved and no next node, so invoking the thread again did nothing: an edge runs inside its node's task, whose writes count as done. A failed node runs again from the saved step.) `after_tools` looks through every `ToolMessage` from the last `tools` step, since `submit_screen` may share a turn with other calls, and tells success by the message's status, not its text: the feedback wrapper sets `status="error"` on every refusal and malformed call. Then:
  - `waiting_for_sign_off` goes to `sign_off`.
  - `in_progress` goes to `release`.
  - Anything else (a hold, or one already released) goes to `END`.

  The graph never works out whether a sign-off is needed. The backend refuses a release that lacks one, whatever the agent does.
- **The model's part ends when the screen is accepted.** The screener loses `release_decision`. Its instructions' "Done" becomes "`submit_screen` has accepted your screen."
- **The statuses follow the brief:**
  - An approve, or a rejection on K4's answers, stays `in_progress` from its screen until the `release` node releases it, which takes a fraction of a second.
  - A rejection that needs a sign-off is `waiting_for_sign_off`.
  - After the sign-off it shows as `in_progress` until it is released.
  - `decided` now means released, or a hold.
- **A screened application never blocks its run.** It needs no model and no run slot to be released. So the run's one-at-a-time check (`in_progress_in`) counts only in-progress applications with no screen. Without this, a signed-off rejection whose resume fails, or an approve whose release fails, would stop every later application in the run.
- **A stop is not a failure.**
  - Ctrl-C or a kill leaves the application `in_progress` with its thread, attempt and months count. The next run carries it on.
  - An error still fails the attempt, as today: the application goes back in the queue, its count is deleted, and it starts afresh on a new thread.
  - So the backend no longer fails in-progress applications when it starts.
  - `finish_run` still fails the run's unscreened in-progress applications, and leaves screened ones for their release. That is safe now: a Ctrl-C no longer finishes a run, and a new run finishes the old one only after carrying it on, so anything still unscreened then did fail. It also stays the cleanup when settling fails twice inside a live run.
- **Nothing happens twice.** The backend makes each step that can rerun after a restart idempotent:
  - Repeating a screen already recorded, or a release already made, returns the application.
  - A different screen on a screened application is refused.
  - On a screened application, `calculate_months` with the same roles returns the stored count, and different roles are refused with 409. So a second process can't change the count behind a stored screen.
  - An application with a screen can no longer be failed, so it can never start afresh and be screened a second time.
- **Who carries on what.** Every branch reads the backend first, and only a thread with no screen ever reaches the model:
  - **The agent service** resumes only a thread that is paused at its interrupt, with a sign-off saved. Anything else it leaves alone. So a sign-off that lands while the CLI is still running the graph doesn't send the service onto a thread that is still running.
  - **The screener closes the gap.** After the graph pauses, it reads the application once more. If the sign-off is already there, it resumes in the same process.
  - **Two resumes can still meet.** A sign-off that lands after the pause is saved but before the screener's re-read can be resumed by both the service and the screener. A new run can race the service the same way. That is harmless: `release_decision` is idempotent, `sign_off` doesn't pause again on a rerun, and the backend writes the `release` step itself, only when it releases. So the record shows one release and one `release` step.
  - **`carry_on`** (a new run, or `uv run -m agent <id>`) dispatches on the application's state:
    - Not `in_progress`: left alone. That covers waiting, waiting for sign-off, decided and left for a recruiter.
    - `in_progress` with a screen: resumes the interrupt if there is one with a sign-off. Otherwise it calls the release function directly, the same one the `release` node uses, and never goes through the graph. (A `Command` on a thread with no checkpoint would start the graph from `START`, and on a thread waiting at `tools` it would run the pending tools.)
    - `in_progress` with no screen and a checkpoint with a next node: invokes with `None`. The next node can't be `route`: it follows only an accepted screen, which the branch above handles.
    - `in_progress` with no screen and no checkpoint: starts the graph on the same thread.
    - `in_progress` with no screen and a checkpoint with no next node (the model stopped with no screen, and settling never ran): settles with `NO_SCREEN`.
    - Whatever branch runs, an error or an end with no screen settles the attempt the way `screen_application` does (`settle`, with the error or `NO_SCREEN`). So the application goes back to waiting with an attempt counted, and is never left in progress with no run.
- **The database is SQLAlchemy Core.**
  - The tables are Core `Table`s, created with `metadata.create_all`.
  - The queries stay SQL written once, in `text()` with named parameters and only SQL that both SQLite and Postgres accept. The few SQLite-only bits are replaced: `INSERT OR REPLACE`, `last_insert_rowid()` and `rowid`.
  - The write lock taken before every check is `BEGIN IMMEDIATE` on SQLite and `pg_advisory_xact_lock` on Postgres. Both are one lock for the whole database, as today. Read-only endpoints don't take the lock (rule 13 covers check-then-write only), so the dashboard's polling never waits on the agent's writes.
  - The search path is set on each Postgres connection to `resumescreener`, so every table and query stays the same.
  - The engine is built in `db.init()` from the settings as they are when `init()` runs, never at import. Each test, and each benchmark, sets its own database and gets it.
- **Connections:**
  - The backend's pool and the agent's checkpointer pool hold at most 4 connections each.
  - `npm run dev` runs two processes on the database (the backend and the agent service), and a CLI run is a third, so the most is 12.
- **Tracing:**
  - Each screener invoke, and each resume, carries a Langfuse `CallbackHandler`.
  - Its `langfuse_session_id` is `<application id>-<thread id>`, so one attempt's traces from before and after a pause sit in one session.
  - With no Langfuse keys, nothing is traced.
- **Without `DATABASE_URL`, the checkpointer is one `InMemorySaver` per process.** That is the tests' setup. Durable state across processes needs Supabase.
- **No test reaches a running process.** An autouse fixture:
  - removes `DATABASE_URL`, the Langfuse keys, `OPENROUTER_API_KEY`, `MODEL_BASE_URL` and `MODEL_API_KEY`;
  - replaces the backend's call to the agent service with a recorder;
  - gives each test a fresh `InMemorySaver`, since existing tests reuse thread ids such as `"t0"`.

  Only the tests of the agent service call itself use the real function, against a closed port. So the pre-commit hook can't resume anything on the dev service while `npm run dev` is up, and a test that forgets its stub model fails instead of calling OpenRouter.

## Decisions for you

1. **What a new run carries on.** The brief says a run "first carries on with any application that was stopped or signed off while the agent was away". Nothing tells a stopped application from one another terminal is still working on. So I recommend scoping it, which also keeps the human-review fix that a run "never touches an application screened alone in another terminal" (`docs/HUMAN_REVIEW_HARNESS.md` #5, `agent/tests/test_run_queue.py:289-298`, `docs/STATUS.md`). Under that scoping, a new run carries on:
   - every in-progress application whose `run_id` is the unfinished run it finishes. Applications now return their `run_id`. `Run.started` isn't used, because it also lists applications that failed back to waiting and were later started alone;
   - every screened application not yet released. That is only the release step, which is idempotent and makes no model calls, so it is safe whoever started it.

   A solo screen that was stopped (`uv run -m agent APP-5001`, killed) is carried on by running the same command again, not by a run. `docs/STATUS.md`'s line "It never touches an application screened alone in another terminal" becomes "It never starts or carries on the model's work on an application screened alone in another terminal; it only releases one that is already screened."

   What's left, for Known limits:
   - One agent at a time: a run still alive in another terminal looks unfinished, and the new run would take over its applications.
   - `uv run -m agent <id>` now carries on any in-progress application, so it can take over a live screen in another terminal, or a live run's current application. Today `start_screening` refuses that: the refusal test, `agent/tests/test_screener.py:275-280`, becomes a carry-on test.

   The backend's idempotent screen, release and count keep either from doing anything twice, but model calls are wasted. The alternative is to carry on every in-progress application, which reverses the `test_run_queue.py` test and that STATUS line.
2. **"A queue run that was stopped is finished by the next run":** I read this as the next run first carrying on with the stopped run's applications, then closing it with a summary that says it stopped. The new run then starts with its own cap. The alternative is to continue the stopped run's to-do list under its old cap, which needs the queue agent checkpointed too.

## Where each rule is enforced

| Rule | Where |
|---|---|
| A rejection is released only after a sign-off, except on K4's answers | `release_decision` endpoint (the existing `requires_sign_off` result on the stored screen) |
| A hold is never released | `release_decision` endpoint |
| Which way the graph goes after a screen | the backend's status, read by the `route` node; the graph applies no rule |
| Only recruiters who may sign off can sign off | `sign_off_rejection`, unchanged |
| A repeated screen or release is done; a different screen is refused | `submit_screen` and `release_decision` endpoints |
| A screened application's count can't change | `calculate_months` endpoint |
| A screened application is never failed or started afresh | `fail_screening` endpoint |
| A screened application doesn't block its run | `in_progress_in` (`start_run_screening`) |
| A stop keeps the attempt; an error counts one | the harness: only an error calls `fail_screening`, in `screen_application` and `carry_on` alike |
| A finished run leaves nothing unscreened in progress | `finish_run` fails its unscreened in-progress applications |
| A release is recorded once | `release_decision` writes the `release` step itself, only when it releases |
| A sign-off reaches the agent only once saved, and stands if the agent can't be reached | `sign_off_rejection`, with a background task after the commit |
| Every check-then-write holds the write lock first, on SQLite and Postgres | `db.connection()` |

## Every reader and writer of the changed statuses

| Reader or writer | What it does now |
|---|---|
| `start_run_screening` / `in_progress_in` | counts only unscreened in-progress applications |
| `calculate_months` | idempotent on a screened application, as above |
| `fail_screening` and `settle` | refused for a screened application; a 409 still means "read the record" |
| `to_screen`, `run_out`, `update_todos` | unchanged: they read only `waiting` and the cap |
| `db.init()` | no longer fails in-progress applications or finishes runs |
| `finish_run` | fails only the run's unscreened in-progress applications. It used to fail every in-progress one; now a screened one is left for the next run's release |
| `Application`, `ApplicationSummary` | return `run_id`, so a run can find its own applications |
| dashboard counts and labels | "In progress" now includes approves about to be released and signed-off rejections |
| `ApplicationPage` | already polls while `in_progress`, so the release shows with no reload |
| `scripts/evaluate.py` | unchanged: it reads only screens |
| `scripts/benchmark.py` | runs on its own SQLite database even with `DATABASE_URL` in `.env` (Phase 1) |
| `e2e/` specs (`dashboard.spec.ts`, `sign-off.spec.ts`) | rewritten for the new statuses and no Release button, through `playAgent` |

## Failure paths that must not spread

One bad application never stops the run, and a sign-off never depends on the agent. These are the new calls on those paths. Each test fails at the harmful moment: after the step it must not undo, inside a run with another application after it, asserting that the next application starts.

- **Langfuse can't be reached, or a callback raises:** LangChain logs a callback error and carries on. Test: a callback that raises, and the screen still completes.
- **A checkpoint write fails after `submit_screen` committed** (Supabase down mid-screen): it raises inside the graph. The screen stands, `fail_screening` is refused, and the application stays `in_progress` without blocking the run. The next run releases it. Test: `put` raises on the call after the screen is accepted.
- **The `route` node's read fails after `submit_screen` committed:** same as above, and the thread stops with `route` next, which runs again when it is invoked. Test.
- **The `sign_off` node's backend read fails:** the attempt ends with the screen stored and the application `waiting_for_sign_off`. The thread isn't paused at an interrupt (its next node is `sign_off`), so the service leaves it. Once the application is signed off, the next run's "screened" branch releases it. Test. This goes in Known limits: such a sign-off waits for the next run.
- **The release fails** (backend down): the screen stands and the application stays `in_progress` without blocking the run. The next run releases it. Test.
- **Carrying on fails** (the thread read, the model, or the same failure twice): `carry_on` has one guard, like `screen_application`'s, and settles the attempt. The application goes back to waiting with an attempt counted, and the run goes on to the next application. Test.
- **The backend can't reach the agent service after a sign-off:** the sign-off is already committed. The background task records a step saying the agent picks the application up on its next run. Test.
- **The agent service's resume fails:** `carry_on`'s guard returns a line, which the service logs, and the application stays `in_progress` for the next run. Test.
- **A sign-off lands before the graph pauses:** the `sign_off` node checks the backend first and skips `interrupt()` when the sign-off is already there. The service leaves a thread that isn't paused. Test.

No rule here turns missing data into unclear, so there are no new bounds to state.

## Phase 1: tracing in Langfuse, and keeping tests off live services

The tracing goes in first, on today's `create_agent` screener, so later phases are traced as they are built.

- `agent/tracing.py`: `traced(application_id, thread_id)` returns the run config's callbacks and metadata: a `CallbackHandler`, `langfuse_session_id` `<application id>-<thread id>` and `langfuse_trace_name` `screen <application id>`. Without both Langfuse keys, it returns nothing.
- `agent/screener.py` passes its thread id to `stream_screen`, which adds `traced(...)` to its config.
- `.env` loads only where the agent is started:
  - `agent/__main__.py` and `scripts/benchmark.py` load it.
  - `scripts/benchmark.py` then removes `DATABASE_URL`, so it keeps its own fresh SQLite database and in-memory checkpoints.
  - `agent/models.py` no longer loads it on import.
  - A `conftest.py` autouse fixture removes `DATABASE_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `OPENROUTER_API_KEY`, `MODEL_BASE_URL` and `MODEL_API_KEY`, so no test can reach Supabase, Langfuse or a model. Phase 3 adds the agent service to it, and Phase 4 a fresh checkpointer for each test.

Success criteria:
- [x] Test: with no Langfuse keys, the screener's config has no callbacks.
- [x] Test: with keys set (and the handler swapped for a recorder), every model call in a stub-model screen carries the session id `APP-5001-<thread>`, the thread id recorded in its `start` step.
- [x] Test: a callback that raises on every event doesn't stop the screen, and the screen is stored.
- [x] Test: with `DATABASE_URL` set in the environment, the benchmark's database is a fresh SQLite file.
- [x] Test: with `OPENROUTER_API_KEY` exported in the shell, a test that builds the default model fails instead of reaching OpenRouter.
- [x] `uv run pytest` is green with `../../.env` moved out of the way.

## Phase 2: our records on Supabase

- `sqlalchemy` joins the project's dependencies (`uv add sqlalchemy`). Before the engine code is written, check its `create_engine` options (`pool_size`, `max_overflow`, psycopg's `options` through `connect_args`) and pysqlite's `BEGIN IMMEDIATE` against the installed source or Context7: the plan review couldn't verify them.
- `backend/settings.py` is the one place the backend reads its environment: `DATABASE_URL`, `RESUMESCREENER_DB` and `RESUMESCREENER_AGENT`. Each is read when it is asked for, never at import. An empty value counts as unset.
- `backend/db.py` builds the engine in `init()`, from the settings as they are then.
  - With `DATABASE_URL`, the engine is `postgresql+psycopg` with `pool_size=4`, `max_overflow=0` and `options=-c search_path=resumescreener`, and the schema is created if it is missing.
  - Otherwise it uses the SQLite file, with `BEGIN IMMEDIATE` on every writing transaction.
  - The tables are Core `Table`s.
  - `connection()` yields a connection in one transaction that holds the write lock before anything else. `reader()` yields one with no lock, for read-only endpoints.
  - The queries in `backend/main.py` move to `text()` with named parameters:
    - The months recount becomes a delete and an insert.
    - Recording a step uses `RETURNING`.
    - Runs gain a `number` column, set to the highest number plus one under the write lock. `get_latest_run` orders by it, in place of `rowid`.
- `backend/seed.py` (`uv run -m backend.seed`) resets and reseeds. On Postgres it drops the `resumescreener` schema, which takes the checkpointer's tables with it; on SQLite it drops the tables. `npm run seed` runs it with `uv run --env-file ../../.env`. Stop `npm run dev` before seeding, because the agent service's checkpointer tables go with the schema. `docs/STATUS.md` says so.
- `npm run dev:backend` passes `--env-file ../../.env`. Playwright's backend gets `DATABASE_URL: ""`, so the end-to-end tests always use SQLite.

Success criteria:
- [x] Every existing backend, agent and script test passes on SQLite with no network, `../../.env` moved out of the way.
- [x] Test: two tests in a row, each with its own `RESUMESCREENER_DB`, each see 25 waiting applications.
- [x] Test: the engine for a Postgres URL uses psycopg, a pool of 4 with no overflow, and the search path `resumescreener`. SQLAlchemy builds an engine without connecting.
- [x] Test: two threads starting the same waiting application at once get one success and one 409.
- [x] Test: `get_latest_run` returns the newest of three runs on SQLite.
- [x] Test: `backend.seed` on SQLite resets a worked queue to 25 waiting applications, with no screens, steps or runs.
- [x] `npm run seed` on Supabase works. Through the Supabase MCP server, the `resumescreener` schema holds our tables, and 25 applications are waiting.
- [x] With `npm run dev` on Supabase, `curl localhost:8100/api/applications` lists 25, and the dashboard loads them (Playwright MCP).

## Phase 3: the backend's durable rules, and the dashboard

- Applications gain a `thread_id` column, set by `start_screening` and `start_run_screening`. `Application` and `ApplicationSummary` return it and the `run_id`.
- `in_progress_in` counts only in-progress applications with no screen.
- `calculate_months` on a screened application returns the stored count for the same roles, and refuses different roles with 409.
- `submit_screen`:
  - It returns the application when the same screen is already recorded, and refuses with 409 a different screen on a screened application.
  - A screen that needs a sign-off goes to `waiting_for_sign_off`, a hold goes to `decided`, and anything else stays `in_progress` for its release.
- `sign_off_rejection`:
  - It moves the application from `waiting_for_sign_off` to `in_progress`, and records the recruiter and the time. The recruiter's name joins the record.
  - After the commit, a FastAPI background task calls the agent service: `POST {RESUMESCREENER_AGENT}/api/applications/{id}/resume`, with a short timeout. The address defaults to `http://127.0.0.1:8102`.
  - If that call fails, the task records a step: "The agent could not be reached; its next run picks this up."
  - The call lives in `backend/agent_service.py`, the one module through which the backend talks to the agent. The autouse fixture replaces it with a recorder in every test but its own.
- `release_decision`:
  - It returns the application if it is already released.
  - It needs a screen that isn't a hold, the application `in_progress`, and a sign-off when the screen needs one. Otherwise it refuses with 409.
  - It sets `released_at` and `decided`, and writes the `release` step in the same transaction, only when it releases.
- `release` joins the step kinds (`backend/schemas.py`'s `StepKind` and `dashboard/src/types.ts`).
- `fail_screening` refuses with 409 when the application has a screen.
- `db.init()` no longer fails in-progress applications or finishes runs. `finish_run` fails only the run's unscreened in-progress applications.
- The agent tests this phase changes, since it ships with the old screener: `agent/tests/test_screener.py:270` (an approve not yet released is now `in_progress`, not `decided`). `agent/tests/test_run_queue.py:418-426` stays green, because `finish_run` still fails the unscreened application.
- The dashboard:
  - `ReleasePanel` loses its button.
  - A released application shows when it was released and, for a signed-off rejection, who signed it off and when.
  - A signed-off application that isn't released yet shows "Signed off by REC-01 Avery Chen at …; the agent releases it next."
  - The page already polls while an application is `in_progress`.
- `e2e/`:
  - A stand-in for the agent service on port 8112 (`e2e/agent-stand-in.mjs`, a Playwright web server) records the calls it gets. Playwright's backend gets `RESUMESCREENER_AGENT=http://127.0.0.1:8112`.
  - `e2e/api.ts`'s `playAgent` releases what the agent would.

The old screener still works against this backend: it releases straight after an approve, and its refused release of a rejection is expected. So this phase is committed alone.

Success criteria:
- [x] Tests: an approve stays `in_progress` until it is released, then is `decided` with `released_at` and one `release` step; a second release returns the same record and adds no step.
- [x] Tests: a rejection on K4's answers is released with no sign-off; a hold is `decided` at once, and its release is refused.
- [x] Tests: a rejection that needs a sign-off waits, and its release is refused. The sign-off moves it to `in_progress` with the recruiter, name and time, still not released. Then the release makes it `decided`.
- [x] Tests: the same screen submitted twice returns the application, with one screen stored; a different screen is refused with 409.
- [x] Tests: on a screened application, `calculate_months` with the same roles returns the stored count; different roles are refused with 409, and the stored count is unchanged.
- [x] Tests: inside a run, a screened approve left unreleased, and a signed-off rejection left unreleased, each leave the next application free to start.
- [x] Tests: `fail_screening` is refused for a screened application. An unscreened one fails as before, its count deleted.
- [x] Tests: restarting the backend leaves in-progress applications and unfinished runs as they were, with attempts unchanged. `finish_run` fails the run's unscreened in-progress application (back to waiting, attempt 1) and leaves a screened one in progress.
- [x] Test: `Application` and `ApplicationSummary` return `run_id` and `thread_id`.
- [x] Tests: a sign-off calls the agent service once, after it is saved, with the application id. With the service on a closed port, the sign-off still returns 200 and stands, and the step is recorded.
- [x] Test: with no agent service running, the whole backend suite makes no outbound call (the recorder is empty in every test but the service's own).
- [x] vitest: no Release button anywhere. A released approve shows its time; a released rejection shows the recruiter and both times; a signed-off one shows that the agent releases it next; a `release` step shows.
- [x] Playwright: after a sign-off on the dashboard, the stand-in on 8112 has `POST /api/applications/APP-5004/resume`, and the page shows "In progress". After a release through the API, the page shows the release, the recruiter and the time within 5 seconds, with no reload.
- [x] `npm run check` is green with `../../.env` moved out of the way.

## Phase 4: the screener as a LangGraph graph

- `agent/graph.py` holds the graph, in the lab's style:
  - **The state:** `messages` with `add_messages`, and `application_id`.
  - **The `agent` node:** it calls the model bound to the screener's tools, forces the screen where the server can (using `agent/forced.py`'s `ask`), and records each tool call or reply as a step. The model is built when the node runs, or passed in, so tests give a stub.
  - **The `tools` node:** `ToolNode(SCREENER_TOOLS, wrap_tool_call=...)`. The context is `ScreenerContext`, built from the application id and passed on every invoke and resume, because LangGraph doesn't checkpoint it. The wrapper is the one feedback helper extracted from `agent/feedback.py`: a malformed call, or a refusal, becomes the exact error with a correct example, and each result is recorded as a step. `read_sections` still records each section read. "The same failure twice" is read from the previous `ToolMessage` in `request.state`, which is checkpointed, so a restart keeps it, and it raises `RepeatedFailure`.
  - **The `sign_off` node:** if the backend has no sign-off yet, it calls `interrupt({"application_id": ...})`.
  - **The `release` node:** it calls `release(application_id)`, a plain function in `agent/graph.py` that calls `release_decision`. `carry_on` calls the same function. The backend records the `release` step.
  - **The edges:**
    - `START` goes to `agent`.
    - `agent` goes to `tools`, or to `END` when the model stops calling tools.
    - `after_tools`: `tools` goes to `agent`, or, after an accepted `submit_screen`, to `route`. It reads nothing.
    - `route`: a node that reads the application and goes to `sign_off`, `release` or `END` by its status.
    - `sign_off` goes to `release`, and `release` goes to `END`.
  - **The limit:** `recursion_limit` stays 60 for each invoke. A carry-on after a kill gets a fresh 60, which goes in Known limits.
- `agent/checkpoints.py`: `checkpointer()` returns a `PostgresSaver` on a psycopg `ConnectionPool(min_size=1, max_size=4, open=True)` when `DATABASE_URL` is set. The connections use `autocommit`, `prepare_threshold=0`, `dict_row` and the search path `resumescreener`. The schema is created if it is missing, then `setup()` runs once. Without `DATABASE_URL`, it returns one `InMemorySaver` per process. The conftest's autouse fixture swaps in a fresh one for each test.
- `ToolNode` keeps its default `handle_tool_errors`. Set to `True`, it would turn `RepeatedFailure` into a `ToolMessage` instead of ending the attempt.
- `agent/screener.py`:
  - It invokes the graph with `durability="sync"`, the application's thread id as the `thread_id`, the context, and `traced(...)`.
  - After a pause, it reads the application once more, and resumes in the same process if the sign-off has landed.
  - `try_screen` and `settle` stay. A `KeyboardInterrupt` is not caught, so a stop leaves the application in progress.
  - `report` stays built from the backend's record (`tools.standing`), which now includes "waiting for sign-off".
- `agent/tools.py` loses `release_decision`, leaving 6 screener tools. `backend/instructions/screen.md` loses its `release_decision` line, and its "Done" says the screen is accepted.
- `agent/feedback.py`: the error-and-example text and the repeat check become one helper, used by the screener's `tools` node and the queue agent's middleware. `stop_on_repeat` goes, since its only remaining caller passes `False`. The `wrap_model_call` in `forced.py` goes. Its `ask` stays, with a new signature that the graph's `agent` node can call: `ask(model, system, messages, draft)`, in place of a `ModelRequest`.

Success criteria (stub model, in-memory checkpointer):
- [x] An approve, and a rejection on K4's answers, are each released once, straight after the screen, with no pause.
- [x] A rejection that needs a sign-off stops at `sign_off`: `get_state(...).next` is `("sign_off",)` with one interrupt, the application is `waiting_for_sign_off`, and nothing is released.
- [x] A hold ends the graph with nothing released and no interrupt.
- [x] After a sign-off through the backend, `Command(resume=...)` releases the application once. Resuming a second time from the paused checkpoint (its `checkpoint_id`) reaches the backend's release again, which returns the application: still one release and one `release` step.
- [x] If the sign-off is already saved when the graph reaches `sign_off`, the graph releases with no pause. If it lands after the pause but before the screener's re-read, the screener resumes it in the same process.
- [x] A screen stopped by `KeyboardInterrupt` raised inside a node after `calculate_months` leaves the application `in_progress` with attempt 0 and its count. Invoking the same thread again with `None` carries on: the earlier tool calls aren't repeated, and it ends with one screen, attempt 0 and the same count.
- [x] A model error fails the attempt: the application is back to waiting with attempt 1 and no count, and its next screen starts on a new thread.
- [x] In a run with a second application after it, each of these leaves the screen stored, the application `in_progress`, and the second application started and screened: a failed release (backend down); `put` raising on the call after the screen is accepted; the `route` read failing. Invoking the first thread again releases it.
- [x] The `sign_off` node's read failing ends the attempt with the screen stored and the application `waiting_for_sign_off`. Signed off, it is released by the next `carry_on` through the "screened" branch.
- [x] `submit_screen` in the same turn as another tool call still routes by the backend's status.
- [x] The same failure twice, with a restart between them, still ends the attempt.
- [x] Every behavior of the old harness still has its test on the graph:
  - the exact error and an example for a malformed or refused call
  - the same failure twice ending the attempt
  - forced, checked and fallback screens
  - the step limit
  - each section read recorded as a step
  - the report built from the backend's record
- [x] `uv run pytest` is green with `../../.env` moved out of the way, with coverage at least 80%.

## Phase 5: the agent's service, and carrying on

- `agent/service.py` is a FastAPI app, the agent's entry point. `POST /api/applications/{id}/resume` (`operation_id="resume_application"`, a one-line docstring, no optional inputs) answers 202. In a background task, it resumes the thread only if it is paused at its interrupt with a sign-off saved. Otherwise it changes nothing. `uv run -m agent.service` starts it on the host and port in `RESUMESCREENER_AGENT` (default 8102, written once in `backend/settings.py`; an address with no port is refused), so the backend and the service never disagree. It builds its checkpointer once at startup (a FastAPI lifespan), so two resumes at once can't build two pools (added after review: `@cache` doesn't lock its first call).
- `agent/screener.py`: `carry_on(application_id, llm)` dispatches as "Who carries on what" says:
  - Not `in_progress`: left alone, with a line.
  - Screened: resumes a signed-off interrupt, or calls `release` directly. It never calls the model.
  - Unscreened with a checkpoint that has a next node: invokes with `None`.
  - Unscreened with no checkpoint: starts the graph on the same thread.
  - Unscreened with a checkpoint that has no next node: settles with `NO_SCREEN`.

  It has one guard, like `screen_application`'s, and settles the same way: an error, or an end with no screen, calls `settle`. It returns a one-line report built from the backend's record. It takes `llm` so tests give a stub.
- `agent/main.py`: before anything else, including the "nothing waiting" check, `run_queue` carries on what Decision 1 scopes, in queue order: the in-progress applications whose `run_id` is the unfinished run, and every screened application not yet released. It then finishes the unfinished run with "The run stopped before it finished; the next run carried on its applications." Then it counts what is waiting and starts the new run.
  - A `KeyboardInterrupt` now leaves the run unfinished, for the next run to finish.
  - Any other error still finishes it with "The run stopped: …".
  - It still never touches an unscreened application screened alone in another terminal.
- `agent/__main__.py`: `uv run -m agent APP-5001` carries the application on if it is `in_progress`, and otherwise screens it alone, as today.
- `package.json`: `dev:agent` is `uv run --env-file ../../.env -m agent.service`, and `npm run dev` starts it beside the backend and the dashboard.

Success criteria:
- [x] Test: the service's `resume_application`, on a rejection paused and then signed off, answers 202, and the application is released once with the recruiter recorded.
- [x] Test: `resume_application` on an application whose graph hasn't reached `sign_off` yet changes nothing and writes no checkpoint. That graph releases on its own when it gets there.
- [x] Test: `resume_application` on a waiting, a decided and a held application answers 202 and changes nothing, with no model call (a stub model that fails if called).
- [x] Test: `carry_on` on a screened application with no checkpoint releases it with no model call.
- [x] Test: a run stopped by `KeyboardInterrupt` partway through an application leaves the run unfinished and the application in progress. The next `run_queue` carries the application on with the same thread, attempts unchanged, one screen and the same count. It then finishes the old run with the stopped summary and starts its own run.
- [x] Test: with nothing waiting, `run_queue` still carries on the unfinished run's application and finishes that run.
- [x] Test: a rejection signed off while no service was running is resumed and released by the next run, before the run starts.
- [x] Test: an unscreened application screened alone, still in progress, is left alone by a new run (the existing `test_run_queue.py` test stays).
- [x] Test: `carry_on` with the checkpointer failing returns a line, the application ends waiting with attempt 1, and the next run still starts.
- [x] Test: `carry_on` whose model raises leaves the application waiting with attempt 1. A new run then finishes the old run, and no application is left in progress.
- [x] Test: `carry_on` on an unscreened thread that ended with no next node settles it with `NO_SCREEN` (waiting, attempt 1), with no model call.
- [x] Test: an application that failed back to waiting from the stopped run, then was started alone and is still in progress, is not carried on by the new run (it is in `Run.started`, but its `run_id` is empty).
- [x] Test: the service's resume failing (the checkpointer raising) answers 202, logs the line, and leaves the application `in_progress` for the next run, which releases it.
- [x] Test: `uv run -m agent APP-5001` on an in-progress application carries it on rather than being refused. It goes through `screener.screen_alone`, which carries on an in-progress application and otherwise calls `screen_application`. The refusal test at `agent/tests/test_screener.py:275-280` stays, since `screen_application` itself still refuses to start one in progress (built so: the CLI's choice sits in one function, and the run's screens keep the refusal).
- [x] `npm run dev` starts all three, and `curl -X POST localhost:8102/api/applications/APP-5001/resume` on a waiting application answers 202 and changes nothing.
- [x] `npm run check` is green with `../../.env` moved out of the way.

## Phase 6: the live checks and the docs

The docs come first, and they cost nothing:
- `docs/SPEC.md`: "The pilot" describes rejections that wait for a sign-off and then are released by the agent, and work that carries on after a stop. The Rules stay as they are.
- `docs/TECH_STACK.md`: SQLAlchemy Core on SQLite or Supabase; the screener as a LangGraph graph with the Postgres checkpointer; the agent service on 8102; Langfuse; `npm run seed`.
- `docs/CODE_STANDARDS.md`:
  - Rule 11 names the agent's parts: the backend client, the tools, the harness (the screener's graph nodes take the middleware's place) and the service.
  - Rule 13 says the lock is taken on SQLite and Postgres, and that read-only endpoints take none.
- `docs/PROCESS.md`: `npm run dev` starts three processes, and `npm run seed` resets the queue with `npm run dev` stopped.
- `docs/STATUS.md`: what is built, the commands, the "never touches" line reworded as Decision 1 says, and the Known limits:
  - One agent at a time: a run still alive in another terminal is taken over by a new run, and `uv run -m agent <id>` takes over a live screen of that application.
  - A stopped solo screen is carried on by `uv run -m agent <id>`, not by a run.
  - If the `sign_off` node's read fails, the sign-off that follows waits for the next run, not the service.
  - Ctrl-C in a queue run finishes the current application (the screener runs on the queue agent's worker thread). A kill stops it partway.
  - A carry-on after a kill gets a fresh step limit.

The live checks are paid, about $0.10 on GPT-6 Luna for at most about 15 screens. They run after your go. Each one reseeds first and caps the run at five, and UnderCover isn't run against the same Supabase project meanwhile:
- [ ] `npm run seed`, `npm run dev`, then `uv run -m agent --cap 5` works five applications. A rejection waits for a sign-off; if none of the five is one, screen the next waiting applications alone until one is.
- [ ] Signed off on the dashboard through the Playwright MCP server, the rejection shows as released within 5 seconds, with the recruiter and the time.
- [ ] Reseeded, a run is started with `--cap 2` and killed (`kill -9`) after its first application's first steps. The next `uv run -m agent --cap 2` carries that application on with the same thread (one `start` step), its attempts unchanged and one screen. It then finishes the stopped run.
- [ ] During the live run, the Supabase MCP server shows no more than 12 connections in `pg_stat_activity` whose user is postgres.
- [ ] Through Langfuse's API, the signed-off application's session has traces from before and after the sign-off.

Each phase is reviewed by the code review agent (`docs/reviews/DURABLE_<n>.md`), with its findings fixed and its process gaps written back, as `docs/PROCESS.md` says. Each phase is committed once its criteria pass. Phase 6's docs are committed before its live checks.
