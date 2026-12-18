# Review: SWARM fix stage, the write lock

**Stage:** the single `pg_advisory_xact_lock` in `db.connection()` is replaced by a row lock on the application (`main.locked_row`), a row lock on the run in the N check (`db.lock_run` in `require_room`), the advisory lock kept in `start_run` alone (`db.lock_run_starts`), and no lock on appends. `GET /api/stats/waits` and `Waits` are removed. **Plan:** `docs/PLAN_SWARM.md`, "Fix stage: the write lock".

I had no diff file, so I read the working tree in full: `backend/db.py`, `backend/main.py`, `backend/evaluations.py`, `backend/agent_service.py`, `backend/tests/test_locks.py`, the end of `backend/tests/test_runs.py`, `agent/dispatcher.py` (around `finish_run` and `stop_running_runs`), `docs/CODE_STANDARDS.md`, `docs/PROCESS.md`, `docs/TECH_STACK.md`, `docs/STATUS.md` (lines 1–45 and 142), and the fix-stage section and Phase 6 of the plan. I checked SQLAlchemy's isolation-level reset in `.venv`.

## Strengths

- **The application lock is right.** All nine writes the plan names, plus the `begin` helper, take `locked_row` as their first read of the application (`main.py:363, 380, 397, 410, 442, 464, 541, 570, 633, 657`). Under READ COMMITTED, a waiting `FOR UPDATE` re-reads the newest version of the row once the first transaction commits. Every later statement in the transaction then takes a new snapshot, so the `screens`, `months` and `sign_offs` reads that follow the lock see what the first transaction wrote:
  - `screen_for` in `submit_screen`, `calculate_months` and `fail_screening`
  - `months_for` in `submit_screen`
  - `signed_off` in `release_decision`

  `calculate_months` (DELETE then INSERT) and `fail_attempt` (DELETE of months) both run under the same application lock, so a count can't be lost or doubled.
- **Write connections really are READ COMMITTED.** `reader()` sets REPEATABLE READ through `Connection.execution_options`. SQLAlchemy registers a reset of that setting as a `finalize_callback` when the connection goes back to the pool (`.venv/.../sqlalchemy/engine/default.py:932-941`), so a pooled connection never carries REPEATABLE READ into `db.connection()`.
- **The N count is sound.** The only writes that can add to `in_progress_in`'s count are `begin` inside a run and `carry_on_in_run` on an unscreened application, and both run under `lock_run`. Every other write on those rows can only lower the count: `park`, `fail`, `submit` (which inserts the screen in the same transaction), a sign-off (the application already has a screen), and a start alone (`run_id` becomes null).
- **No deadlocks.** No path takes an application lock after a run lock. `finish_run` and `stop_running_runs` lock only `runs` rows and no application. `start_run` inserts new rows only. No write touches two applications.
- **`start_run` is correct.** The advisory lock is its first statement, so the "no run is running" check and `MAX(number)+1` both read after the previous start has committed. `stop_running_runs` and `finish_run` only ever lower the set of running runs.
- **Appends lock nothing, as the plan says:** `record_step`, `record_model_call`, `record_work` and `agent_service.resume_after_sign_off`.
- **The removal is clean.** No `Waits`, `waits` or `stats/waits` is left in any `.py`, `.ts` or `.tsx` file.

## Critical

None.

## Important

### 1. A run's status is checked before the run is locked, so a start can land in a finished run, and `finish_run` is a check-then-write with no lock

**Where:**
- `backend/main.py:396-398`: `start_run_screening` calls `running_run`, an unlocked read, and only later `require_room` → `lock_run`.
- `backend/main.py:409-419`: `carry_on_in_run` does the same, and skips the run lock entirely when the application is already screened.
- `backend/main.py:914-924`: `finish_run`.
- `backend/db.py:296`: `lock_run` selects `1` and the status is never checked again.

**The defect.** Rule 13 says "A write that checks state first locks only the rows it checks, before the check". Two places break it:
- `start_run_screening` reads the run's status (`running`) before taking the run's lock. When it does take the lock, it discards the row it locked. If `finish_run` commits in between, the start waits on the run's row lock, then goes ahead into a finished run.
- `finish_run` checks `running` with no lock at all, reads every application for `run_summary`, then runs `UPDATE runs ... WHERE run_id = :run_id`, which has no status condition.

The old global lock made each of these one atomic step. This change reintroduced the race.

**Failure scenario A.** In `agent/dispatcher.py:166-169`, `finish_run` runs in a `finally`. If `dispatch` raises while a branch thread is still between `running_run` and `require_room`:
1. `finish_run` reads APP-X as `waiting` for its summary, then commits `finished`.
2. The branch's `lock_run` waits, then gets the lock and does not recheck.
3. APP-X becomes `in_progress` in a finished run.

The stored summary says "Back in the queue: APP-X", and the run's page lists APP-X as in progress. For an evaluation, the copy is then refused by `submit_screen` as belonging to a finished evaluation, and the attempt fails.

**Failure scenario B.** A second dispatching process (a notebook or CLI calling `run_evaluation`, alongside the service) calls `stop_running_runs` while the first process's `finish_run` is between its check and its UPDATE. The UPDATE then overwrites `stopped` with `finished`. Two `finish_run` calls on one run (a client retry) both pass the check, and the second overwrites `finished_at`, `client_retries` and `summary`.

The plan's claim (line 319) that "`stop_running_runs` and `finish_run` are single `UPDATE`s on the run row, so they need no lock" is wrong for `finish_run`. It is a check, then reads of many rows, then an UPDATE.

**Fix.** It keeps the lock order: application first, then run.
1. Make `db.lock_run` return the locked row (`SELECT status FROM runs WHERE run_id = :id FOR UPDATE`), and have `require_room` refuse with 409 unless the status is `running`.
2. In `finish_run`, take `lock_run` first, before `running_run` and `run_summary`. This takes no application lock, so it can't deadlock.
3. In `carry_on_in_run`'s screened branch, which skips `require_room`, recheck the run's status under `lock_run` too.
4. For `submit_screen` on a copy (`main.py:578-585`), lock the run's row with `FOR SHARE`, after the application. Submits in one run then don't queue behind each other, but they do serialise against `finish_run`'s summary.
5. Correct plan line 319.

**Test.** Add one SQLite test that a start into a run whose status changed to `finished` after `running_run` is refused, by monkeypatching `main.running_run` to return a stale `running` row. Add one `test_locks.py` case that `finish_run` sends the run's `FOR UPDATE` first.

### 2. No test fails if a write goes back to `row_for`

**Where:** `backend/tests/test_locks.py:23-44`.

**The defect.** The tests prove only that the helpers emit `FOR UPDATE`. Nothing ties the nine endpoints, or `begin`, to `locked_row`, or checks that `start_run_screening` and `carry_on_in_run` lock the application before the run.

**Failure scenario.** Someone changes `locked_row(conn, id)` back to `row_for(conn, id)` in `submit_screen`. All 369 tests still pass, because SQLite's `BEGIN IMMEDIATE` still serialises the writes, and the Postgres double-screen race is back. Plan success criterion 333 is ticked, but it covers only the helpers. PROCESS.md asks the reviewer: "Would each test fail if the code it covers broke?"

**Fix.** Add one test that wraps `main.locked_row` and `db.lock_run` in a spy that records `(name, id)`:
- Drive each of the nine endpoints once through `client`, and assert that each one called `locked_row` for its application.
- For `start_run_screening` and `carry_on_in_run`, assert that the order is `locked_row` and then `lock_run`.
- Assert that `record_step`, `record_model_call` and `record_work` record nothing.

Take the list of endpoints from the test's own literal, not from a list in the code.

## Minor

1. **`docs/PLAN_SWARM.md:301`** says "Rule 13 is now removed from `docs/CODE_STANDARDS.md`". It was rewritten, not removed (`CODE_STANDARDS.md:15`), and `STATUS.md:40` says "Rule 13 … now says this". **Fix:** "Rule 13 is rewritten to say this."
2. **`docs/PLAN_SWARM.md:352`** is a Phase 6 criterion that still asks that "`GET /api/stats/waits` gives the lock's count, total and longest wait … recorded in `docs/STATUS.md`". That endpoint no longer exists, so the criterion can't be met. **Fix:** rewrite it, for example as the seconds outside the model per application at N=25 against N=5.
3. **`docs/TECH_STACK.md:11`** still says "the backend counts how long its writes wait for the write lock (`GET /api/stats/waits`)". The plan's Files list (line 326) said to update TECH_STACK "if it names the lock", and it does. **Fix:** drop that clause.
4. **`docs/PLAN_SWARM.md:333`** says "the SQL compiled for each dialect". The test reads raw SQL text through a fake connection (`test_locks.py:8-20`); nothing is compiled by a dialect. **Fix:** say "the SQL sent on each dialect, through a recording connection".
5. **`docs/PLAN_SWARM.md:318`** says "No path takes them the other way round". That is true today, but finding 1's fix makes `finish_run` take the run's lock. It still takes no application lock afterwards, so the claim holds. Say so in the plan once fixed.

## Review questions

- **Where is each business rule enforced?** In the backend:
  - application state: `locked_row` plus `require_status` (`main.py:131`)
  - the N slots: `require_room` (`main.py:330`)
  - one run at a time: `start_run` (`main.py:784-787`)
  - a copy kept in its evaluation: `require_belongs` (`main.py:345`) and `submit_screen` (`main.py:578`)

  The run-status checks are unlocked; see Important 1.
- **For each failure that must not spread, what happens on each call?** Unchanged by this stage. A refused start is a 409, as before. The new failure modes are a lock wait, bounded by the request and the 300-second pool timeout, and Important 1's stale run status.
- **Is any logic, wording, limit or backend path written twice?** No. `locked_row` reuses `row_for`'s query and its 404, and `on_postgres` is the one dialect check for the new helpers (`reader()` and `init()` still use their own `dialect.name` checks). No error text is matched.
- **Do the agent's tools sit in one module?** Not touched by this stage.
- **Are the agent's instructions free of backend rules?** Not touched by this stage.
- **Does anything act on more than it owns?** `stop_running_runs` stops every running run, including one owned by another live process. That predates this stage, but with the lock gone it can now interleave with that process's `finish_run` (Important 1, scenario B).

## Earlier findings

- **SWARM_PLAN finding 5 and SWARM_2** (the lock's waits measured by `GET /api/stats/waits`): superseded on purpose. The lock is gone, and so is its measurement. Minor 2 and Minor 3 are the stale lines this left.
- **HARNESS_FIX_1** (a start alone and a start in a run on one application must not both win): still covered on Postgres. Both take `locked_row` on the same application. On SQLite, `test_a_start_alone_and_a_start_in_a_run_never_both_win` still covers it.
- **DURABLE_2** (`reader()` uses REPEATABLE READ only, and `connection()` stays READ COMMITTED): still correct. With no advisory lock, the first `FOR UPDATE` in each write now plays the part the advisory lock did.
- **SWARM_5_FIX's open Minor** (a test for starting again after a give-up): not part of this stage, and not checked.

## Declined to judge

- **Whether the Postgres locks behave as described on Supabase.** No test reaches Postgres, and I can't run anything. The plan's live criteria (lines 334-341) are unticked.
- **`npm run check` passing (pytest 369):** I took the caller's figures.
- **Whether LangGraph keeps branch threads running after `graph.invoke` raises.** Important 1, scenario A, relies on a branch still being in flight when `finally: finish_run` runs. I didn't read LangGraph's executor. The race exists whenever any start overlaps a finish, whatever starts it.
- **`stop_running_runs` returning a count read before its UPDATE.** The count can be off by one under a concurrent finish. It is cosmetic.
- **Performance at N=25 from the 4-connection pool.** The plan's Known limit says each step still waits on that pool, and the live runs are still to come.

## Process gaps

- **Important 1:** rule 13 already covers it ("locks only the rows it checks, before the check"), and so does this file's check line 37. Both were applied to applications but not to the run's status. Add a check line: "For each write that reads another table's row as a guard (a run's status, an evaluation's status), is that row locked, or rechecked under its lock, before the write? A lock taken after the check, whose row is then discarded, does not cover it."
- **Important 2:** no existing rule or question covers it. Add a check line: "For a lock that the test database can't take (a Postgres row lock under SQLite), is there a test that every write that should take it calls the lock helper, in the stated order, so swapping it back to a plain read fails a test?"
- **Plan line 319** (Important 1): PROCESS.md line 20 already asks to list every reader and writer of the rows a guard covers. Extend it: "For each write the plan says needs no lock, quote its statements and show it does no check before the write."

## Verdict

**Not ready to proceed.** The application row lock, the N check's run lock, the lock order and the `start_run` advisory lock are correct, and so is the READ COMMITTED reasoning behind them. Two things have to be fixed first:
- Lock the run's status before it is checked, in `start_run_screening`, `carry_on_in_run`, `finish_run`, and `submit_screen` for copies. As written, a start can land in a finished run, and `finish_run` can overwrite a stop. Correct the plan's claim about `finish_run` too.
- Add a test that fails when one of the nine writes stops taking `locked_row`.

Both fixes are small. After them, and the four doc corrections, the live Supabase checks in the plan are the next step.

## What was done

- **Important 1:** fixed in one place. `running_run` now takes the run's row lock (`db.lock_run`, `FOR UPDATE`) before it reads the status, so every caller checks a locked status:
  - `start_run_screening`, `carry_on_in_run` (both branches) and `park_screening` take `locked_row` first, then `running_run`.
  - `finish_run` takes `running_run` only, so no application lock follows a run lock.
  
  `require_room` no longer takes a lock of its own; it is called with the run already locked. `submit_screen` on a copy takes the run's row `FOR SHARE` (`db.lock_run(..., share=True)`) before it reads the evaluation's status. The plan's line on `finish_run` is corrected. The suggested stale-run monkeypatch test isn't needed, because `running_run` can no longer read a status before locking it. `test_a_running_run_is_locked_before_its_status_is_read` checks that order in the SQL sent.
- **Important 2:** `backend/tests/test_locks.py` has a spy on `main.locked_row` and `db.lock_run`. It drives each write through the client and asserts:
  - the six application writes (start, months, screen, sign-off, release, fail) call `locked_row` first;
  - the three run writes (start in run, carry-on, park) call `locked_row` then `lock_run`;
  - `finish_run` calls only `lock_run`;
  - the three appends call neither.
  
  Checked by mutation: with `submit_screen` changed back to `row_for`, the test fails.
- **Minor 1–5:** fixed in `docs/PLAN_SWARM.md` and `docs/TECH_STACK.md`.
- **Process gaps:** the two check lines are added to `.claude/agents/code-review-agent.md`, and the "quote its statements" line to `docs/PROCESS.md`.
- `npm run check` is green with `.env` moved away: pytest 373 at 99%, vitest 81, Playwright 15.
