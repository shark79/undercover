# Code review: harness fix, stage 1

The code review agent's summary, saved word for word. Stage: the backend owns the run rules, the instructions are goals, the process docs (fixes for `docs/HUMAN_REVIEW_HARNESS.md` items 4, 5 and 7). Reviewed against the working tree on 2026-12-05.

## Code review: stage 1 (backend owns the run rules, instructions, process docs)

Backend tests: 51 pass. Ruff: clean. I checked that the parallel-start test really proves the lock: in a scratch copy with `BEGIN IMMEDIATE` removed, it fails with `[200, 200]`.

**Critical**: none.

**Important**
- `backend/main.py:221-230` and `:483-498`. Verified with a scratch threaded test. Only `start_run_screening` takes the write lock. `begin()` (when an application is screened alone) and `finish_run` both read and then write without it.
  - What goes wrong: a run starts APP-5001. Inside the run's lock window, `POST /api/applications/APP-5001/start` from another terminal still reads `waiting`. Its UPDATE then waits for the lock and runs anyway.
  - Result: both calls return 200, `run_id` is overwritten to NULL, and `finish_run` leaves APP-5001 `in_progress`. That breaks review item 5 from the other direction.
  - `finish_run` has the same gap: its `stuck` SELECT runs before any transaction, so a start that commits in between is never failed.
  - Fix, in one place: `db.connection()` runs `BEGIN IMMEDIATE` on every connection, and the line at `:251` is dropped. Add a test where an alone start and a run start race on one application.

**Minor**
- `main.py:260` repeats `begin`'s `require_status` (`:225`). The "in progress in this run" query is written twice (`:255`, `:488`). Both break rule 10.
- `queue.md:3,8,18` restate rules the backend now enforces: one at a time, the cap, failed twice. `screen.md:16` restates "Never release a hold". That breaks rule 12. Either drop these lines, or amend rule 12 to allow stating a limit the agent needs in order to plan.
- `docs/STATUS.md:5,7` don't yet say a reseed is required (an old db has no `run_id`/`started` columns, so starts and `get_latest_run` return 500), or list `start_run_screening`/`get_run`.
- `update_todos` has no test for the accepted `left_for_recruiter` case.

**Review questions**
- Where are the rules enforced? The backend now does it, at `main.py:244-275` and `:450-480`. Copies remain in the agent (`agent/main.py:71,99`); that is stage 2.
- What happens when a call fails? The backend side is `finish_run` (`:483`), tested. The agent's path is stage 2.
- Anything written twice? See Minor. The agent's `missed()` duplicates `to_screen` (stage 2).
- Tools in one module? Stage 2.
- Instructions as goal, inputs and done? Yes, apart from the restated rules above.
- Anything acting on more than it owns? `finish_run` is scoped to its run, but the race above defeats that.

**Declined to judge**
- Screening quality after the rewrite of `screen.md`: that needs evals or a live run.
- `db.init` failing every in-progress application, including another terminal's: the design accepts this.
- The dashboard's `max_attempts` diff in the tree: it belongs to stage 2. It reads correctly.

**Process gaps**
- Important finding: nothing in the rules covers it. New rule for `CODE_STANDARDS`: "Every check-then-write on shared state runs in one transaction that takes the write lock first, on every endpoint that writes those rows."
- New Check line for this file: "For each new lock or guard, list every other writer of the same rows and confirm it honours the guard."
- Agent file: "Load first" step 2 is wrong. Calling the `code-review` skill starts a forked review, which breaks the no-subagents rule. Write its findings standard into this file instead.

**Verdict**: Not ready. Fix the locking gap first; it is one place in `db.connection()` plus a test. The rest can go into stage 2.

## What was done

- Important: `db.connection()` now opens every transaction with `BEGIN IMMEDIATE`; the extra line in `start_run_screening` is gone. New test `test_a_start_alone_and_a_start_in_a_run_never_both_win` failed with `[200, 200]` before the fix and passes after.
- Minor: `in_progress_in()` replaces the duplicated query; the repeated `require_status` is gone. Rule 12 now allows a limit or definition the agent needs to plan; "Never release a hold" is dropped from `screen.md`. New test for an accepted `left_for_recruiter`. STATUS is updated with the agent refactor (stage 2).
- Process gaps: rule 13 in `docs/CODE_STANDARDS.md`; the "every other writer" Check line and the inline findings standard in `.claude/agents/code-review-agent.md`.
