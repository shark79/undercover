# Re-review: SWARM fix stage, the write lock

**Stage:** the fixes to `docs/reviews/SWARM_LOCK.md` ("What was done"). **Plan:** `docs/PLAN_SWARM.md`, "Fix stage: the write lock".

I had no diff file, so I read the working tree:
- `backend/db.py` in full.
- `backend/main.py`: lines 70–160 and 305–932, which cover every write, `locked_row`, `running_run`, `require_room`, `run_for`, `run_summary`, `start_run`, `stop_running_runs` and `finish_run`.
- `backend/tests/test_locks.py` in full, and the `client`, `make_screen` and `new_run` fixtures in `conftest.py`.
- `backend/evaluations.py` `copy_set`, which only inserts.
- From the docs: `docs/CODE_STANDARDS.md`, the "Reviewing" and "Planning" sections of `docs/PROCESS.md`, `docs/TECH_STACK.md`, `docs/STATUS.md` lines 1–45, and `docs/PLAN_SWARM.md` lines 18–31, 59, 165 and 295–358.

## Strengths

- **Important 1 is fixed at the root.** `running_run` (`main.py:713-723`) now calls `db.lock_run` (`FOR UPDATE`) before `run_for` reads the status. Under READ COMMITTED, `run_for` is a new statement, so it sees whatever a finish or a stop committed while it waited. Every caller is covered:
  - `start_run_screening`, `carry_on_in_run` (both branches, since the screened branch now goes through `running_run` too) and `park_screening` call `locked_row` first, then `running_run`.
  - `finish_run` calls `running_run` before `run_summary`.
- **Scenario A is closed.** A start that waited on `finish_run`'s run lock reads `finished` and gets a 409. A copy's `submit_screen` that waited on `FOR SHARE` reads `finished` at `main.py:580-586` and is refused.
- **Scenario B is closed.** If `finish_run` holds the run, `stop_running_runs`'s `UPDATE … WHERE status = 'running'` waits for it, re-checks the row after the commit and skips it. If the stop commits first, `finish_run` reads `stopped` and gets a 409. A retried `finish_run` reads `finished` and gets a 409, so nothing is overwritten.
- **The lock order holds everywhere.**
  - Application before run: `start_run_screening`, `carry_on_in_run`, `park_screening`, and `submit_screen` (`locked_row` at 570, the run `FOR SHARE` at 579).
  - Only the run: `finish_run` takes the run and reads applications with plain `SELECT`s. `stop_running_runs` locks only `runs` rows.
  - Nothing else: `start_run` takes the advisory lock and inserts new rows only (`copy_set` is all INSERTs).
  - No path takes an application after a run, so no path can deadlock.
- **FOR SHARE and FOR UPDATE work together.** Copy submits in one evaluation hold `FOR SHARE` together and don't wait for each other. They queue against a start, carry-on or park (`FOR UPDATE`) and against `finish_run`. No transaction takes `FOR SHARE` and then `FOR UPDATE` on the same run, so no upgrade can deadlock. A start waiting behind share holders holds only its own application, which no submit needs.
- **Nonexistent ids fail cleanly.** For an unknown run, `lock_run` locks no row and `run_for` raises 404. The 404 inside `engine().begin()` rolls back, which releases the application lock already taken. An unknown application gets its 404 from `locked_row` before any run lock.
- **No unlocked check-then-write is left that this stage touches.** The application checks run under `locked_row`, and every run-status check sits behind `lock_run`. `start_run` checks under the advisory lock. The appends' `known()` checks only that the row exists, and runs and applications are never deleted.
- **Important 2 is mostly fixed.** The spy patches `main.locked_row` and `db.lock_run`, the names the code looks up when it is called. The endpoint list is the test's own literal. Changing `submit_screen` back to `row_for` makes the screen case fail, as reported. Swapping `locked_row` and `running_run` in a run write fails `locks[:2]`. Dropping `running_run` from `finish_run` fails `locks == [("lock_run", run_id)]`.
- `test_a_running_run_is_locked_before_its_status_is_read` pins the order of the SQL sent, so moving `lock_run` after `run_for` fails it.
- **Minors 1–5 of the first review are fixed.** Plan lines 301, 318 (now with the deadlock claim), 333 and 352 are updated, and `TECH_STACK.md:11` no longer names the lock.

## Critical

None.

## Important

### 1. Nothing tests that `submit_screen` on a copy takes the run's lock

**Where:**
- `backend/main.py:578-586`
- `backend/tests/test_locks.py:91-123`

**The defect.** `test_every_write_that_checks_an_application_locks_it_first` drives `submit_screen` on `APP-5001`, a queue application, so the copy branch never runs. `test_a_write_in_a_run_locks_the_application_then_the_run` covers start, carry-on and park, but not submit. The only other test of the shared lock, `test_a_run_lock_is_shared_on_request_and_never_taken_on_sqlite`, calls the helper directly.

Plan line 333 claims "each write in a run then `lock_run`". This is the class of gap this file's check line 39 now asks about, and the one the first review's Important 2 raised.

**Failure scenario.** Someone deletes `db.lock_run(conn, row["run_id"], share=True)` at line 579, or moves it after `run_for`. All tests still pass, because SQLite's `BEGIN IMMEDIATE` serialises everything. On Supabase, the first review's scenario A comes back for copies:
1. A copy's submit reads its evaluation as `running`.
2. `finish_run` commits `finished` with a summary listing the copy as "Still in progress".
3. The submit then inserts its screen into the finished evaluation. The scoreboard counts that screen, but the stored summary contradicts it.

The spy also drops the `share` flag. A change from `FOR SHARE` to `FOR UPDATE` would pass, which would serialise every copy's screen in an evaluation.

**Fix.** Make the spy record `share`, as `("lock_run", run_id, share)`. Then add one case:
1. Start an evaluation with `new_run(kind="evaluation")`.
2. Start a copy in the run (`E<n>-APP-…`) and count its months.
3. Clear the spy and submit the screen.
4. Assert `locks[:2] == [("locked_row", copy), ("lock_run", run_id, True)]`.

Update the existing run-write assertions to expect `False`.

## Minor

1. **Plan lines still describe the old lock.**
   - **`docs/PLAN_SWARM.md:18`** says the N check runs "under the write lock". That lock is gone.
   - **`docs/PLAN_SWARM.md:165`** says "The write-lock wait is measured on Postgres around the advisory lock alone, and on SQLite around the whole begin". That timing code was removed (line 324).
   - **`docs/PLAN_SWARM.md:325`** lists "`require_room`'s run lock". `require_room` now takes no lock, and the run lock is in `running_run` (`main.py:330-334, 713-723`).

   **Fix:** say "with the run's row locked" at line 18, drop the measurement sentence at line 165, and say "`running_run`'s run lock" at line 325.

## Review questions

- **Where is each business rule enforced?** In the backend:
  - application state: `locked_row` plus `require_status` (`main.py:84, 131`)
  - a running run, under its lock: `running_run` (`main.py:713`)
  - N: `require_room` (`main.py:330`), called after `running_run`
  - one run at a time: `start_run` under the advisory lock (`main.py:791-793`)
  - a copy kept in its evaluation: `require_belongs` (`main.py:344`) and `submit_screen` (`main.py:578-586`)
- **For each failure that must not spread, what happens on each call?** Unchanged by these fixes. The run-status refusals are still 409s, which the dispatcher already handles. Lock waits are bounded by the 300-second pool and HTTP timeouts.
- **Is any logic, wording, limit or backend path written twice?** No. The run-status check exists once, in `running_run`. `require_room` lost its own lock. `on_postgres` is the dialect check for the lock helpers. No error text is matched.
- **Do the agent's tools sit in one module?** Not touched.
- **Are the agent's instructions free of backend rules?** Not touched.
- **Does anything act on more than it owns?** `stop_running_runs` still stops every running run. It is now serialised against `finish_run` by the run's row lock, so it can no longer be overwritten (the first review's scenario B).

## Earlier findings

- **SWARM_LOCK Important 1** (a run's status checked unlocked, and `finish_run` a check-then-write): fixed (`main.py:713-723, 921, 579`).
- **SWARM_LOCK Important 2** (no test ties the writes to `locked_row`): fixed for the nine application writes, the three run writes, `finish_run` and the appends. The copy branch of `submit_screen` is still open (Important 1 above).
- **SWARM_LOCK Minors 1–5:** fixed. Minor 1 above covers three further stale plan lines the first review did not list.
- **SWARM_LOCK process gaps:** both check lines are in `.claude/agents/code-review-agent.md` (lines 38–39), and the "quote its statements" sentence is in `docs/PROCESS.md:25`.
- **HARNESS_FIX_1, DURABLE_2:** still hold, as the first review found. Nothing in these fixes touches them.

## Declined to judge

- **The Postgres locks' behaviour on Supabase itself:** no test reaches Postgres, and I can't run anything. The plan's live criteria (lines 334–341) are unticked.
- **The figures `npm run check` reports (pytest 373, vitest 81, Playwright 15):** I took them as reported. I also took the mutation result for `submit_screen` and `row_for` as reported.
- **`finish_run`'s summary in a dispatch:** submits, fails and releases on queue applications take no run lock, so one that commits during `finish_run` is missing from the summary. Under the old global lock the same write could still land after the finish, so this is not a regression. It needs a branch still in flight at the `finally`, which I didn't check in LangGraph.
- **`park_screening` taking the run `FOR UPDATE` when `FOR SHARE` would do:** a park only lowers the count and parks are rare, so this is only a small contention cost.
- **`stop_running_runs` returning a count read before its UPDATE:** cosmetic, as the first review said.

## Process gaps

- **Important 1:** this file's check line 39 covers it ("is there a test that every write that should take it calls the lock helper"), but the fix applied it to only one branch of `submit_screen`. Add a check line: "For a write with a branch that takes an extra lock (a copy, an evaluation, a flag), does the lock test drive that branch, and does the spy record the lock's mode (shared or exclusive), so removing the lock or changing its mode fails a test?"

## Verdict

**Not ready to proceed.** It needs one small test first. The design is now right:
- every run-status check is behind the run's row lock;
- `finish_run` and `stop_running_runs` can't overwrite each other;
- the lock order is application then run on every path, with no deadlock between `FOR SHARE` and `FOR UPDATE`;
- unknown ids get a clean 404.

The one gap is that the copy branch of `submit_screen`, which closes the first review's scenario A for evaluations, has no test. Removing its `FOR SHARE` would pass the whole suite. Add the copy-submit case to the spy test, with the lock's mode recorded, and fix the three stale plan lines. After that the live Supabase checks are next.

## What was done

- **Important 1:** the spy records each run lock's mode, as `("lock_run", run_id, share)`. A new test, `test_a_copys_screen_shares_its_evaluations_lock_after_the_copy`, starts an evaluation and starts and counts a copy in it. It then asserts that the copy's screen calls `locked_row` for the copy, then `lock_run` on the evaluation with `share=True`. The run-write and `finish_run` assertions now expect `False`. Checked by mutation: with `share=False` in `submit_screen`, the test fails.
- **Minor 1:** plan lines 18, 165 and 325 are fixed.
- **Process gap:** the check line on a branch that takes an extra lock, and on recording the lock's mode, is added to `.claude/agents/code-review-agent.md`.
- `npm run check` is green with `.env` moved away: pytest 374 at 99%, vitest 81, Playwright 15.
