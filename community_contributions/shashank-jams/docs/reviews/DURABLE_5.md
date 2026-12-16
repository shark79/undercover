# Code review: DURABLE Phase 5, the agent's service and carrying on

**What I read:**
- The diff (`/private/tmp/claude-501/s/867049544944/scratchpad/durable_5.diff`).
- These files in full: `agent/service.py`, `agent/screener.py`, `agent/main.py`, `agent/__main__.py`, `agent/api.py`, `agent/graph.py`, `agent/checkpoints.py`, `package.json`, `agent/tests/test_carry_on.py`, `agent/tests/test_cli.py`, `agent/tests/stubs.py` and `conftest.py`.
- The changed section of `agent/tests/test_run_queue.py`, lines 1-80 and 270-440.
- `docs/STATUS.md`, all of `docs/PLAN_DURABLE.md`, `docs/DURABLE.md`, `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md` and `docs/PROCESS.md`.
- `backend/agent_service.py`, `backend/settings.py`, `backend/main.py` lines 160-653 (start, fail, finish, runs, sign-off and release), and the pool settings and `fail_attempt` in `backend/db.py`.
- `docs/reviews/DURABLE_4_FIX.md`, plus everything in `DURABLE_1`-`DURABLE_4` that mentions phase 5.

I ran nothing and did not open `data/evals/`.

## Critical

None.

## Important

**1. Two resumes at once on a newly started service can build two checkpointer pools, so the service can hold more than 4 connections.** `agent/checkpoints.py:17-18`, reached from `agent/service.py:21-23,35` through `agent/graph.py:164`.

- **The defect:** `checkpointer()` is a `@functools.cache` singleton, built lazily on its first call.
  - `functools.cache` does not lock while the function runs. Python's docs say the wrapped function "may be called more than once if another thread makes an additional call before the initial call has been completed and cached."
  - The service is the first caller that can make that first call from two threads at once. FastAPI runs each sync background task (`resume_and_log`) in its threadpool, so two resume requests run in parallel.
  - The CLI is not exposed. When `carry_on_stopped` has work, it builds the checkpointer in the main thread. Otherwise the first build is in `screen_application`, and a second parallel `screen_application` is refused at `start_run_screening` before it reaches `graph.build`.
- **How it fails:**
  1. `npm run dev` starts, and the service has not built its checkpointer yet.
  2. A recruiter signs off two rejections within the time it takes to open the pool and run `saver.setup()` on Supabase, about a second or two.
  3. Both background tasks call `checkpointer()`, and each builds a `ConnectionPool(min_size=1, max_size=4, open=True)`.
  4. Only one pool is cached. The other stays open for the life of the process, because its worker threads keep it alive.
  5. The service now holds 5 connections at rest and up to 8 under load. With the backend's 4 and a CLI run's 4, that is above the brief's limit of 12, and can go past the free plan's 15.
  6. Right after `npm run seed` the schema is fresh, so two `setup()` migrations can also collide. One resume then fails. It is logged and left for the next run, so that part is recoverable.
- **The fix (smallest first):**
  - Build the checkpointer once at service startup: a FastAPI `lifespan` that calls `checkpoints.checkpointer()` before any request is served.
  - Or make the build itself single-flight: a module-level `threading.Lock` around a cached inner builder, which the conftest then clears in place of `checkpointer.cache_clear()`.
  - Either way, add a test: with `checkpoints.checkpointer` wrapped in a counter, start `TestClient(service.app)` and send two resumes; assert it was built once.
  - Also correct the plan's "Connections" line if you keep the lazy build.

## Minor

**1. Two functions that do different jobs share a name.** `backend/agent_service.py:17` and `agent/screener.py:181`.
- `CODE_STANDARDS` rule 10: "Never give two functions in one module, or two functions that do different jobs, the same name".
- `backend.agent_service.resume_after_sign_off` tells the service about a saved sign-off and records the unreachable step. `agent.screener.resume_after_sign_off` checks for a paused thread and carries it on.
- The rule's exception covers only the API and tool functions that share operation ids, so it does not apply here.
- **Fix:** rename the screener's function, for example `resume_if_paused`.

**2. The service's default address is written twice, and the two copies can disagree.** `agent/service.py:42` against `backend/settings.py:7`.
- The service listens on `address.port or 8102` and `address.hostname or "127.0.0.1"`. The backend posts to `settings.agent_url()` as it stands.
- **How it fails:** with `RESUMESCREENER_AGENT=http://127.0.0.1` (no port), the backend posts to port 80 while the service listens on 8102.
  - Every sign-off then records "The agent could not be reached".
  - That breaks the plan's "so the backend and the service never disagree" and rule 10's "write each … limit once".
- **Fix:** pass `port=address.port` and let a URL without a port fail loudly. Or keep the default only in `settings.py`, for example a `settings.agent_port()`.

**3. Nothing tests that the service logs the line its resume ends on.** `agent/tests/test_carry_on.py:267` (`test_a_failed_resume_leaves_the_rejection_for_the_next_run`).
- The plan's criterion is "answers 202, logs the line, and leaves the application `in_progress`". The test checks the 202 and the status, not the log.
- If `resume_and_log` stopped calling `log.info`, every test would still pass, and a failed resume would leave no trace in the service's output.
- **Fix:** use `caplog`, and assert that a record starting `f"{APP}: could not be resumed"` is logged at INFO on `uvicorn.error`.

**4. Three lines in `docs/STATUS.md` and one docstring no longer match the code.**
- **`.env` loading (`STATUS.md:23`):** it says `.env` is loaded only in `agent/__main__.py` and `scripts/benchmark.py`. `agent/service.py:40` loads it too.
- **Ctrl-C in a queue run (`STATUS.md:16`, and the `screen_application` docstring at `agent/screener.py:117-119`):** both say Ctrl-C leaves "its application in progress".
  - In a queue run the screener runs on the queue agent's `ToolNode` worker thread. Ctrl-C reaches only the main thread, so the screen runs to the end while the run stays unfinished.
  - Phase 6 already plans this Known limit. These two lines say the opposite meanwhile.
- **The sign-off timing limit (`STATUS.md:114`):** it says a sign-off landing "in the moment between" waits for the next run. The ordering leaves no such window:
  - The service only checks after the sign-off is committed.
  - The screener's re-read only happens after the pause is saved (`durability="sync"`, then `get_state`, then the read).
  - So the sign-off is either before the re-read, which sees it, or after the pause is saved, which the service sees. The worst case is the two resumes the plan accepts.
  - **Fix:** drop the line, or replace it with the real limit: without `DATABASE_URL`, the service never sees the CLI's in-memory thread, so the next run releases it.

## Review questions (`docs/PROCESS.md`, Reviewing)

- **Where is each business rule enforced?** In the backend, and nothing in this stage applies one.
  - `carry_on` and `resume_after_sign_off` only dispatch on the stored status, the screen, the sign-off and the checkpoint (`screener.py:146-158,190-197`).
  - The release, and its need for a sign-off, stay in `release_decision` (`backend/main.py:480-501`).
  - The service's operation has `operation_id="resume_application"`, a one-line docstring and only a path parameter (`service.py:26-36`).
- **Failure paths, and their tests:**
  - **The application read fails:** `carry_on` returns "could not be carried on" (`screener.py:168-171`), and `resume_after_sign_off` returns "could not be resumed" (`:198-199`). Tested: `test_carrying_on_with_the_backend_down_returns_a_line`.
  - **The checkpointer fails:** the attempt settles to waiting with attempt 1 and the next run starts. Tested in a stopped run: `test_a_failing_checkpointer_settles_the_carry_on_and_the_next_run_starts`.
  - **The model fails:** nothing is left in progress and the old run is finished. Tested: `test_a_carry_on_whose_model_fails_leaves_nothing_in_progress`.
  - **Settling fails:** the line says the outcome could not be recorded. Tested: `test_a_carry_on_whose_outcome_cannot_be_read_returns_a_line`.
  - **The service's resume fails:** the 202 and the next run's release are tested. The log is not (Minor 3).
  - **A KeyboardInterrupt:** `run_queue` catches only `Exception` (`main.py:90`), so the run is left unfinished. Tested: `test_an_interrupt_leaves_the_run_and_its_application_for_the_next_run`. The next run finishes it: `test_a_stopped_run_is_carried_on_and_finished_by_the_next`.
  - **A backend failure in `carry_on_stopped`'s own calls** (`get_latest_run`, `list_applications`, `finish_run`) raises out of `run_queue`. That is the same as the existing `waiting_applications` call, and no other application is in flight at that point.
- **Is anything written twice, or error text matched?**
  - The default port, in `service.py:42` and `settings.py:7` (Minor 2).
  - The function name `resume_after_sign_off` (Minor 1).
  - No error text is matched as a string. `get_latest_run` is one new API function that follows the operation id.
- **Are the tools in one module, apart from the harness?** Yes. The service is its own module and imports only `screener` and `backend.settings`.
- **Are the instructions a goal, inputs and done?** Unchanged in this stage.
- **Does anything act on more than it owns?**
  - `carry_on_stopped` (`main.py:59-69`) takes in-progress applications whose `run_id` is the unfinished run, or any screened one.
  - `begin` sets `run_id = NULL` for a screen alone (`backend/main.py:294-299`), and `finish_run` fails only by `run_id` (`:627`). So a new run never invokes the model on, or fails, an unscreened screen running alone in another terminal.
  - For a screened application it only releases or resumes, and the backend never fails a screened one (`:346-349`).
  - Tests: `test_an_application_started_alone_after_failing_in_a_run_is_left_alone` (it fails under `Run.started` scoping), and `test_run_queue.py:289` (it fails without the `stopped and` short-circuit).
  - `uv run -m agent <id>` taking over a live screen is Decision 1's documented limit (`STATUS.md:108`).

## Your specific checks

- **Does every state have a branch, and do the branches match "Who carries on what"?** Yes.
  - `carry_on`:
    - Not `in_progress`: left alone.
    - Screened, paused, with a sign-off: resumed.
    - Screened, any other checkpoint or none: `graph.release` directly. Screened, paused and unsigned can't be `in_progress`, and a hold is `decided`.
    - Unscreened with a next node: invoked with `None`.
    - Unscreened with no checkpoint: started on the same thread.
    - Unscreened with values and no next node: settled with `NO_SCREEN`, with no model call.
  - The `NO_SCREEN` and screened-release tests use `FailingModel`, and each would fail on the wrong branch, since the report would carry the model error or say "not released".
  - `resume_after_sign_off`: no thread, no sign-off, not `in_progress`, or not paused each leaves the application alone. Otherwise it calls `carry_on`.
  - `test_the_service_leaves_a_thread_that_has_not_paused` pins the paused guard: without it, `carry_on` would release directly. The waiting, decided and held test can't pin the status guard on its own, because `carry_on` also leaves those alone. The outcome is still right.
  - The service can never call the model. It only reaches `carry_on` on a screened application, and a screened application can't become unscreened.
- **Postgres connections per process:**
  - Backend: 4 (SQLAlchemy `pool_size=4`, `max_overflow=0`, `db.py:137-140`; `agent_service` uses the same pool).
  - Agent service: 4 (one lazily built `PostgresSaver` pool), but up to 8 under the race in Important 1.
  - A CLI run: 4.
  - Total: 12, as the brief asks, apart from that race. `--reload`'s supervisor process holds none.
- **Windows:**
  - `dev:agent` is a `uv run` command.
  - The service is sync uvicorn with the sync psycopg pool in threadpool threads, so there is no async Postgres connection.
  - Nothing else in this stage is POSIX-only.
  - Whether Ctrl-C can break a blocked lock wait on Windows is under Declined to judge.
- **Would each test fail if its code broke?** Yes, for every carry-on test I mutated in my head, apart from the missing log assertion (Minor 3). The ordering "before the run starts" is pinned indirectly: with the carry-on after `start_run`, `start_run` would be refused with "A run is unfinished".

## Earlier findings

- **DURABLE_4_FIX Minor 1** (the "sign-off saved before the pause" test couldn't fail): fixed. It records calls to `interrupt` (`agent/tests/test_graph.py:135`).
- **DURABLE_4_FIX Minor 2** (the plan's dispatch bullets): fixed, `PLAN_DURABLE.md:27-29`.
- **DURABLE_4 Minor 3 and the criterion's caveat** ("released by the next `carry_on` through the screened branch"): now tested. `test_the_service_leaves_a_thread_that_has_not_paused` ends with `carry_on` releasing, on a thread whose next node is `sign_off`.
- **DURABLE_3's phase-5 items:**
  - The "until durable phase 5 … reseed" Known limits are gone.
  - The `UNREACHABLE` step text ("its next run picks this up") is now true: `test_a_rejection_signed_off_while_no_service_ran_is_released_by_the_next_run`.
  - The pre-commit hook hazard is still closed: the `agent_calls` recorder stays autouse, and the service tests use an in-process `TestClient(service.app)`.
- **DURABLE_4's declined "two processes running `setup()` at once":** still not judged across processes. Important 1 is the in-process case.

## Declined to judge

- **What a `Command(resume=...)` does on a thread another process has just resumed** (the race between the service and a run): I didn't check it against LangGraph's source or docs. The release is idempotent either way.
- **Whether Ctrl-C can interrupt the main thread's wait on the `ToolNode` executor on Windows:** it's platform-specific and I didn't verify it. Phase 6's Known limit covers how it behaves.
- **Phase 6's docs** (`PROCESS.md:3`, which still says two processes, `TECH_STACK.md` and `SPEC.md`): out of this stage.
- **The live connection count in `pg_stat_activity`:** that is Phase 6's paid check.

## Process gaps

- **Important 1:** no rule or Check line covers a lazily built process-wide resource whose first call can come from two threads. The nearest, the Check line on async clients reused across event loops, is about loops, not threads. New Check line for `.claude/agents/code-review-agent.md`:
  - "For each lazily built process-wide resource (a pool, a client, a `@cache` singleton): can its first call come from two threads at once (a web service's background tasks, a tool node's parallel calls)? Build it at startup or under a lock, so a race can't build two."

## Verdict

**Not ready to tick yet, but close.**
- The carry-on dispatch, Decision 1's scoping, the KeyboardInterrupt change and the service's operation all match the plan, and their tests would fail if the code broke.
- Fix Important 1 first, with a startup warm-up or a lock and one test. Then fold in the four Minors, which are a rename, the port, a `caplog` assertion and three doc lines.
- A short review of the fix is enough after that.

## What was done

- Important 1: the service builds its checkpointer once at startup, in a FastAPI lifespan, before any request. A test counts the builds: one at startup, still one after two resumes. With the lifespan's build removed, it fails; restored, it passes. The plan's service line says so. Process gap: the Check line is in `.claude/agents/code-review-agent.md`.
- Minor 1: the screener's function is `resume_if_paused`.
- Minor 2: the service takes its host and port from `settings.agent_url()` alone, and refuses an address with no port.
- Minor 3: the failed-resume test asserts the "could not be resumed" line is logged on `uvicorn.error`. With `log.info` removed, it fails; restored, it passes.
- Minor 4: STATUS says the service loads `.env` too, that Ctrl-C in a queue run lets the current screen finish while the run stays unfinished (the docstring too), and replaces the sign-off timing line with the real limit: without `DATABASE_URL`, the service can't see a thread the CLI paused.
