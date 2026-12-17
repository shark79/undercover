# Review: SWARM_2, Phase 2 of docs/PLAN_SWARM.md

**Stage:** the dispatcher replaces the queue agent. It covers `agent/dispatcher.py`, the reshaped `runs` table, the run's N limit with self-exclusion and parking, `carry_on_in_run`, the work list, `finish_run`'s summary from the records, `stop_running_runs`, `get_latest_dispatch`, the write-lock wait stats, 300-second timeouts, a checkpoint saver per thread, rate limits and timeouts let through `try_screen` and `try_carry_on`, and the removal of the queue agent.

**What I reviewed against:** `docs/PLAN_SWARM.md` (Phase 2 and the design sections), `docs/SWARM.md`, `docs/SPEC.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md`, `docs/reviews/SWARM_PLAN.md` and `docs/reviews/SWARM_1.md`.

**How:** I read the diff file list and the agent parts of the diff. Then I read in place `backend/main.py`, `backend/db.py`, `agent/screener.py`, the dispatcher, `agent/checkpoints.py`, `agent/graph.py` (build), `conftest.py`, `agent/tests/test_dispatcher.py`, `test_checkpoints.py`, `test_cli.py`, `RunPanel.tsx`, `QueuePage.tsx`, `backend/agent_service.py` and `docs/STATUS.md`. For LangGraph I checked the code installed in this folder's `.venv` (langgraph 1.2.24: `pregel/_retry.py`, `pregel/_runner.py`, `runtime.py`, `channels/binop.py`, `graph/state.py`). The repo root's `.venv` has 1.2.12, which is not the one this project runs on.

## Strengths

- **No error can leave the `work` node except a rate limit or a timeout, and those can't cancel the other branches.**
  - `worked` (`agent/dispatcher.py:280-297`) wraps every call in one guard. `work` re-raises only `RETRYABLE`, and `park` catches its own failure.
  - In LangGraph 1.2.24, `PregelRunner.commit` adds the error's id to `_handled_exception_ids` (`_runner.py:607-611`) before `FuturesDict.on_done` checks `should_stop` (`_runner.py:134`). So an error routed to the error handler never stops the other branches.
  - `run_with_retry` sleeps inside the task (`_retry.py:694`), so a retrying branch keeps its `max_concurrency` slot. That is why leaving the application itself out of the count is enough.
  - `node_attempt` counts from 1 (`_retry.py:627-629`), so `node_attempt >= ATTEMPTS` is true exactly on the last try.
- **The self-exclusion and the N check run under the write lock.** `in_progress_in(..., besides)` (`backend/main.py:277-293`) and `require_room` run in `start_run_screening` and `carry_on_in_run`. A screened application holds no slot, and a parked one holds none.
- **`parked` is cleared by every writer that should clear it:** `begin` (`main.py:315`), `carry_on_in_run` (`:365`), `submit_screen` (`:540-544`) and `db.fail_attempt` (`db.py:296`).
- **Decision 5 is kept.** `carry_on_in_run` refuses a screen started alone (`main.py:355-359`), and `get_run_work` lists only in-progress applications whose run is a dispatch (`main.py:795-798`). Both are tested (`test_a_screen_alone_in_progress_is_not_carried_on_by_a_dispatch`, `test_work_does_not_settle_or_take_over_a_screen_started_alone`).
- **An empty work list can't crash `dispatch`.** The `results` channel starts as `[]` (`binop.py:91`), so `state["results"]` always exists.
- **The failure-path tests do harm at the right moment.** Each runs inside a dispatch of six, fails one application, and asserts the others end decided. The N=1 parking test puts the rate-limited application first.
- **An existing store is covered:** `docs/STATUS.md:3` and `:117` give the reset commands for SQLite and Supabase.

## Critical

None.

## Important

1. **`agent/checkpoints.py:23` (`@cache def shared()`), reached first from parallel branches by `agent/dispatcher.py:344-358`.**
   - **Defect:** `run_dispatch` never builds the shared pool before the fan-out. The screener first reaches it through `graph.build` → `checkpoints.checkpointer()` → `shared()` (`agent/graph.py:215`), on N worker threads at once. `functools.cache` doesn't lock while the function runs: the Python docs say it "may be called more than once if another thread makes an additional call before the initial call has been completed and cached".
   - **Who is exposed:** only the service builds the pool at startup (`agent/service.py:25`). The dispatch path that `docs/STATUS.md:1` and `:115` document for Phase 2, `python -c "from agent.dispatcher import run_dispatch; ..."`, does not.
   - **Failure scenario:**
     - On Supabase, opening a `ConnectionPool` and running `CREATE SCHEMA` takes hundreds of milliseconds, so all N branches of the first superstep can each build a pool.
     - Each pool keeps at least one connection (`min_size=1`) until the process exits, and the losing pools are never closed.
     - At N=25 that is up to 25 pools against the plan's budget of 12 connections (Phase 6 criterion). It can hit Supabase's client limit, and a branch whose pool can't connect then waits up to `POOL_TIMEOUT` (300 s) and fails an attempt.
     - With `InMemorySaver` (the tests, or no `DATABASE_URL`), a branch that loses the race saves its thread to a saver nobody else reads. A later `get_state`, carry-on or resume then finds the thread empty.
   - **Tests:** none catch it. `test_checkpoints.py` always calls `checkpointer()` on the main thread first.
   - **Fix:** call `checkpoints.shared()` at the top of `run_dispatch`, or of `dispatch`, before `graph.invoke`. Add a test that clears the cache, counts how many `InMemorySaver`s are built, runs `run_dispatch(3, ...)`, and asserts exactly one.

## Minor

1. **Rule 10 is broken: two functions with different jobs share the name `work`.**
   - `agent/dispatcher.py:299`, the node: runs `worked` in a fresh context and parks on the last try.
   - `agent/screener.py:250`, `screener.work`: works one application.
   - `docs/CODE_STANDARDS.md` rule 10: "Never give two functions in one module, or two functions that do different jobs, the same name."
   - Fix: rename the local to `work_node`. The graph's node can still be registered as `"work"`, as in the lab.
2. **The sign-off "unreachable" step now promises something that doesn't happen for a screen started alone.**
   - The step text is `backend/agent_service.py:8`, `UNREACHABLE = "...its next run picks this up."`, and `docs/STATUS.md:9` says the same.
   - After this stage, a dispatch carries on only applications with a `run_id`. The removed `carry_on_stopped` used to release any screened application.
   - Scenario: a rejection screened with `uv run -m agent APP-5011` is signed off while the service is down. The recruiter reads "its next run picks this up", but no dispatch ever will; only `uv run -m agent APP-5011` releases it.
   - The test that covered this case was rewritten to screen through a dispatch (`test_carry_on.py:902`), so the solo case now has no test.
   - Fix: change the wording (for example "the next dispatch, or the application's own command, picks this up") and say it in Known limits. Or let `get_run_work` include screened in-progress applications with no run, since releasing them needs no model.
3. **`docs/STATUS.md:28` says "`#/instructions` shows both sets of instructions"**, but line 26 and `InstructionsPage` now show only the screener's. Fix: "shows the screener's instructions, read only".
4. **`.claude/agents/code-review-agent.md:33` still says "the queue agent's tool calls in one turn run in parallel threads".** Fix: "the dispatcher's branches, and the screener's tool calls in one turn, run in parallel threads".
5. **`agent/screener.py:227-228`, `carry_on`'s docstring, says "the same command, or the next dispatch, carries it on".** For a screen started alone only the command does (decision 5). Fix: "the same command carries it on, or the next dispatch if it was in a run".

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?**
  - N slots: `require_room` and `in_progress_in`, under `db.connection()` (`backend/main.py:277-304`).
  - N from 1 to 25: `StartRun.at_once` (`backend/schemas.py:298`).
  - One run at a time: `start_run` (`main.py:739-740`).
  - The work list and its order: `get_run_work` (`main.py:788-800`).
  - The summary: `run_summary` (`main.py:704-732`).
  - Parking: `park_screening` (`main.py:376-399`).
  - The dispatcher only asks the backend; nothing deterministic sits in the agent or the dashboard.
- **For each failure that must not spread, what happens when each call on its path fails?**
  - The first or second `get_application` in `worked`: caught, a result line returned (`dispatcher.py:295-296`). Tested (`test_a_failed_read_in_the_work_node_does_not_stop_the_others`).
  - `carry_on_in_run` or the start refused: reported, attempts unchanged, so no second try. Tested.
  - The screen fails: settled by `screen_application` or `settled_carry_on`, then a second try. Tested once and twice.
  - Settling fails twice: "the outcome could not be recorded"; the slot stays held until the next dispatch (Known limit, `STATUS.md:132`).
  - A rate limit or timeout: through `RetryPolicy`, parked on the last try (`dispatcher.py:309-313`), reported by the error handler. Tested, including at N=1 with the failing application first.
  - `park` fails: logged, and the slot stays held (Known limit). Tested at N=6 only, where no branch is waiting for a slot.
  - A record post fails: logged. Tested.
  - The list fails: the run is still finished in the `finally` (`dispatcher.py:354-357`). Tested.
  - A kill: the run stays running until `stop_running_runs`. Tested.
- **Is any logic, wording, limit or backend path written twice? Is error text matched as a string?**
  - The backend paths are only in `agent/api.py:160-188`.
  - `ATTEMPTS` serves as both the `RetryPolicy`'s `max_attempts` and the park check, one constant.
  - No error text is matched in the product. Tests match result lines.
- **Do the agent's tools sit in one module, apart from the harness?** Yes. `agent/tools.py` lost `QUEUE_TOOLS` and `QueueContext`. The dispatcher is harness, and calls only `screener.work`.
- **Are the agent's instructions a goal, inputs and a definition of done?** `queue.md` is removed and `screen.md` is unchanged.
- **Does anything act on more than it owns?**
  - `run_dispatch` calls `stop_running_runs` unconditionally (`dispatcher.py:350`). A second `run_dispatch` started while one is alive (two terminals running the STATUS command) stops the live run and carries on its in-progress applications. That is acknowledged in Known limits (`STATUS.md:128`).
  - Phase 3's service busy flag is the planned guard.
  - `carry_on_in_run` never takes over a screen started alone.

## Agent file Check lines that apply

- **Every exit frees its slot:** success (screened), an error (`fail_attempt`), retries run out (`park`) and a kill (the next dispatch moves the application into its own run). A failed park and a failed settle are Known limits.
- **The item doesn't count against itself:** the `besides` argument. Tested by the N=1 retry and the N=1 carry-on.
- **"Latest" reads:** `get_latest_dispatch` filters `kind = 'dispatch'` (`main.py:773-777`).
- **A table's new columns:** reset commands are in `docs/STATUS.md:3` and `:117`.
- **Lazily built process-wide resources:** Important 1.
- **Signature changes:** `start_run`, `finish_run` and `get_latest_run` changed. Grepping `docs/DEMO*.md`, `labs/` and `scripts/` finds no stale call. `scripts/benchmark.py`'s change of behaviour is in Known limits.

## Earlier findings

- **SWARM_PLAN 1 (a parked application frees its slot; test at N=1 with it first):** fixed. Parking moved into the node, a departure the plan records and that I confirmed in `_runner.py:311-329`: the handler is submitted after the pending branches.
- **SWARM_PLAN 2 (self-count; second try only when attempts went up):** fixed (`main.py:288`, `dispatcher.py:288-292`).
- **SWARM_PLAN 3 (`try_carry_on` lets the two errors through):** fixed (`screener.py:201-202`), tested on both paths.
- **SWARM_PLAN 4 (`stop_running_runs` on each accepted start; busy flag in a `finally`):** due in Phase 3. `run_dispatch` already calls it.
- **SWARM_PLAN 5 (designed waits and lock stats):** fixed.
  - 300 s on the agent's HTTP client (`api.py:61`), the psycopg pool (`checkpoints.py:17`) and SQLAlchemy (`db.py:40`).
  - The lock wait is counted (`db.py:135-151`, `:236-243`) and returned by `GET /api/stats/waits`.
- **SWARM_PLAN 6 (`get_latest_dispatch`):** fixed.
- **SWARM_PLAN minors:**
  - The retry counter: fixed in Phase 1.
  - Decision 5: kept and tested.
  - Tiny on `labelled_applications`, and the forced and checked counts: Phase 4.
- **SWARM_1 minors 1-3:** fixed in Phase 1, and still hold.

## Declined to judge

- **The service's resume and a dispatch carrying on the same signed-off application at once:** the plan puts the "being resumed" exclusion in Phase 3, and nothing starts a dispatch alongside the service until then.
- **Ctrl-C on the `run_dispatch` command marks the run `finished`, not stopped, while worker threads may still be screening:** this is a dev-only command until Phase 3 runs dispatches inside the service.
- **`finish_run`'s summary leaves out a screened application still in progress (release pending):** it is counted in the decision totals, and the plan doesn't ask for it.
- **The SQLite wait stat includes the pool wait:** documented as a departure.
- **`agent/forced.py` turning a rate-limited forced call into a checked screen:** a known effect that Phase 4 counts.
- **`npm run check`:** I can't run it. I rely on the orchestrator's figures: pytest 275 at 98.67% coverage, vitest 45, Playwright 9.
- **The docs sweep of SPEC, TECH_STACK and CODE_STANDARDS beyond the lines this stage touched:** that is Phase 6.

## Process gaps

- **Important 1** should have been caught by the agent file's Check line, "For each lazily built process-wide resource ... can its first call come from two threads at once ... Build it at startup or under a lock". The plan applied it to the service only. A planning line would catch the class earlier, in `docs/PROCESS.md` Planning:
  - "For each process-wide resource built lazily (a pool, a client, a cached singleton), list every entry point that can reach it first (the service, a CLI, a notebook, a dispatch's branches), and build it in each one before any fan-out."

## Verdict

Not ready until Important 1 is fixed. It is a one-line fix plus one test. Once it's done, the stage is ready to proceed to Phase 3: the dispatcher's error isolation, the N slot accounting, parking and the per-thread saver are correct against the installed LangGraph 1.2.24, and every failure path Phase 2 names has a test. Fix Minors 2 to 5 in the same commit; they are wording only. Minor 1 is a rename.

## What was done

- Important 1: `dispatch` builds `checkpoints.shared()` before `graph.invoke`, so every branch finds the pool built. New test `test_a_dispatch_builds_the_checkpoint_saver_once_before_its_branches` clears the cache, makes the saver slow to build, runs a dispatch at N=3, and asserts one saver; it fails without the fix (checked) and passes with it.
- Minor 1: the node is `work_node`, still registered as `"work"`.
- Minor 2: the wording. `UNREACHABLE` now says "the next dispatch picks this up, or for a screen started alone, its own command (uv run -m agent <id>)", and `docs/STATUS.md` says a dispatch never carries on a screen started alone. The alternative (a dispatch releasing screened solo applications) was not taken, to keep decision 5 whole.
- Minors 3 to 5: the STATUS line, the agent file's races line and `carry_on`'s docstring are corrected.
- Process: the suggested Planning line is added to `docs/PROCESS.md`.
