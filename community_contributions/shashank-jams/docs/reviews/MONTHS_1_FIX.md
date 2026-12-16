# Code review: fixes after MONTHS_1 (PLAN_MONTHS phases 1 and 2)

I reviewed this against `docs/PLAN_MONTHS.md`, `docs/SPEC.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md`, `data/screening_rubric.md` sections 2, 3 and 5, and `docs/reviews/MONTHS_1.md`.

- **Diffs:** the fix diff `/private/tmp/claude-501/s/867049544944/scratchpad/months_1_fix.diff`, with the stage diff `months_1.diff` for context.
- **Files read in full:** `backend/months.py`, `backend/main.py` (lines 60-400), `backend/db.py`, `backend/schemas.py` (`Role`/`Count`), `backend/tests/test_months.py`, `backend/tests/test_screening.py` (helpers and new test), `agent/tests/test_run_queue.py`, `agent/tests/stubs.py`, `agent/screener.py`, `agent/feedback.py`, `agent/tools.py`, `scripts/test_benchmark.py`, `e2e/api.ts`, `docs/PROCESS.md` and `docs/CODE_STANDARDS.md`.
- **Not opened:** `data/evals/`.

## Strengths

- **Important 1 is fixed where all callers go through.** `months_of` (`backend/months.py:45-47`) reads a missing end as "present" on the longest reading only. `is_open` (`:104`) is now true only for a weighted role with no start.
  - A known start with no end cannot run past the application date, so the longest count is a real upper bound.
  - Overlaps are still counted once, because the longest reading goes through the same `best` map in `total`.
  - The shortest reading is unchanged, and "pass" is still judged on the shortest reading only (`:106`).
- **The new tests would fail if the fix were reverted.** `test_a_missing_end_runs_at_most_to_the_application_date` (`test_months.py:112`) expects `(10, 28, "fail")`. I recomputed it: 2024-01..2024-10 is 10 months, and 2025-06..2026-11 is 18 months, so 28 < 36. Before the fix this test gave `longest=None` and `unclear`. `test_a_missing_end_that_could_reach_the_threshold_is_unclear` covers the other side (0 to 18 against 12).
- **The changed pass test still checks what its name says.** `test_a_missing_date_does_not_matter_when_the_dated_roles_pass` now uses `role(None, None)`, so it still asserts `longest is None` on the path that stays open.
- **Minor 1 is fixed in the one shared place.** The `DELETE FROM months` is inside `begin` (`main.py:271`), which both start endpoints call. It runs after `require_status(..., "waiting")` in the same `BEGIN IMMEDIATE` transaction (rule 13).
  - A decided or waiting-for-sign-off application can never reach `begin`, so a count behind a stored screen is never deleted.
  - `test_a_new_attempt_starts_with_no_count` (`test_screening.py:258`) would fail without the delete, because `start()` counts first.
- **Minor 2 is fixed.** The benchmark test now counts first and asserts `tool_calls == 3` and `decision == "approve"`. It would fail if the screen were refused.
- **Minor 3 is fixed, and the new in-run test can tell success from failure.**
  - The `calculate_months` tool calls `api.calculate_months` through the module (`tools.py:87`), so the monkeypatch takes effect.
  - The feedback middleware catches only `api.Refused` (`feedback.py:63`), so the `RuntimeError` reaches `try_screen`.
  - The test asserts `attempts == 1`, the second application decided, the first one decided on retry, and the run finished. If the error were swallowed as tool feedback, the first attempt would be decided with `attempts == 0` and the test would fail.
- **Minor 4 is fixed.** The plan now has line 80, and `e2e/api.ts` counts before it submits.
  - Its `ROLES` (2020-01 to present) pass K1 and K2 for every seeded `submitted_on` (2026-11).
  - That matches `screenBody`'s all-pass knock-outs, and a reject with all knock-outs passing is allowed by `refusal`.

## Critical

None.

## Important

None.

## Minor

1. **The shortest reading still counts a role with one known end as 0 months, though its known month is certain. A clear pass within one month of the threshold comes back "unclear".** (`backend/months.py:45`)
   - **Defect:** `months_of` returns `[]` on the shortest reading whenever `end is None`, and always when `start is None`. A role with a known start certainly covers its start month, because the rubric counts both ends ("from its start month to its end month, both included", `screening_rubric.md:29`). A role with a known end certainly covers its end month.
   - **Scenario:** the application is dated 2026-11. K2 roles: AI role 2025-01 to 2025-11 (11 months) and AI role 2026-10 to null.
     - `shortest = 11`, `longest = 11 + 2 = 13`, so the result is `unclear`.
     - The true minimum is 12, because 2026-10 is certain. So K2 is a clear pass.
     - The backend refuses a screen with K2 `pass` ("K2 is unclear from the months count, not pass"), and then "An unclear knock-out is a hold" forces a hold. That breaks `screening_rubric.md:18` ("A clear case is never held").
   - **Scope:** this only happens when the dated roles fall within one month (half a month for part-time) of the threshold. That is why it is Minor.
   - **Revisiting MONTHS_1:** it declined this as "immaterial once Important 1 is fixed". That is not quite right. It is the same class as Important 1, and it fails the new Check line ("unclear only when the known bounds still allow both outcomes").
   - **Fix:**
     - On the shortest reading, count only the known month: in `months_of`, `last = role.end or ("present" if longest else role.start)`, and do the same for a null start with a known end.
     - Then `line()` reports the real covered months instead of "not counted".
     - Add one test: 11 dated months plus a missing-end role is a K2 `pass` with `months == 12`.
     - Fix it now or note it for later; it does not block the commit.
2. **The plan still puts the `e2e/api.ts` change in phase 3** (`docs/PLAN_MONTHS.md:67`: "`e2e/api.ts`'s `playAgent` takes a count before it submits"). The change is now in this commit (MONTHS_1 "What was done", Minor 4).
   - **Effect:** the phase 3 review will find that item already done, or flag it as missing from phase 3's diff.
   - **Fix:** move that bullet to phase 2, or add a clause to line 80 saying `e2e/api.ts` goes with phases 1 and 2 so the end-to-end tests stay green between commits.

## Review questions (`docs/PROCESS.md`)

- **Where is each business rule enforced?**
  - The missing-end bound and the open missing start: `backend/months.py:45-47` and `:104`.
  - A fresh count per attempt: `backend/main.py:271`.
  - The tools and the prompt add nothing (`agent/tools.py:82-90`; `screen.md` is unchanged by the fix).
- **For each failure that must not spread, what happens when each call fails, and is it tested?**
  - Backend down during a count: `try_screen` (`screener.py:76-82`), then `settle`. Tested in a run at `test_run_queue.py:192`, with the next application decided and the run finished.
  - A malformed count twice: `test_run_queue.py:168`, unchanged.
  - The new `DELETE` inside `begin` adds no failure path. It runs in `begin`'s transaction, and a 409 rolls it back.
- **Is anything written twice? Is error text matched as a string?**
  - The thresholds and weights are only in `months.py:15-23`.
  - `ROLES` exists in `agent/tests/stubs.py:52` and in `e2e/api.ts:44`. These are test fixtures in two languages, not product logic.
  - Only tests match the calculation line text.
- **Do the agent's tools sit in one module, apart from the harness?** Yes. The fix does not touch `agent/tools.py`.
- **Are the agent's instructions a goal, inputs and a definition of done, with no backend rule restated?** Yes. `screen.md` is unchanged, and it says nothing about missing dates.
- **Does anything act on more than it owns?** No. `begin` deletes only the count of the application it moves to in progress, and only from `waiting`. A decided application's count, which backs its stored screen, is out of reach.

## CODE_STANDARDS rules

- **Rule 4:** no new guard; the existing `try_screen` boundary is reused.
- **Rule 8:** the counting rule stays in the backend.
- **Rule 10:** the "present" logic is reused through `month_of` rather than written again.
- **Rule 13:** the `DELETE` runs under the `BEGIN IMMEDIATE` lock that `db.connection()` takes.
- **Rules 1-3, 5-7, 9, 11 and 12:** nothing in the fix bears on them.

## Earlier findings

- **MONTHS_1 Important 1** (a missing end treated as unbounded): fixed at `months.py:45-47` and `:104`, tested at `test_months.py:112` and `:119`. The plan's line 10 is updated. A narrower relative remains as Minor 1 above.
- **MONTHS_1 Minor 1** (a count surviving a failed attempt): fixed at `main.py:271`, tested at `test_screening.py:258`.
- **MONTHS_1 Minor 2** (the benchmark test passing for the wrong reason): fixed at `scripts/test_benchmark.py:51` and `:65-67`.
- **MONTHS_1 Minor 3** (the backend-down test not run inside a run): fixed at `agent/tests/test_run_queue.py:192`.
- **MONTHS_1 Minor 4** (the staged docs and the working tree disagreeing): fixed. Line 80 is in the plan, and STATUS.md is deferred to phase 3, as the caller scoped. A leftover plan inconsistency is Minor 2 above.
- **MONTHS_1 process gaps:** the Check line is in `.claude/agents/code-review-agent.md:44`, and the planning step is in `docs/PROCESS.md:20`. Both are written for the class of mistake.
- **W2D1 LAB findings:** still fixed. The fix does not touch the `Role` pattern (`schemas.py:51`), the same-year years-only clamp (`months.py:50-54`, with `role.end` correctly replaced by `last`), the K2 grouping (`:99`), or the overlap-weight test.

## Declined to judge

- `dashboard/src/components/MonthsPanel.tsx:8` says "at least N months, a date missing" when `longest` is null, which now means a missing start only. That is phase 3, which is out of scope.
- An application left for a recruiter keeps its last attempt's count, with no screen. Whether the dashboard should show it is a phase 3 display question, and the behaviour predates the fix.
- I can't confirm that the Playwright suite passes after the `e2e/api.ts` change. The checks run were ruff, pyright and pytest. Reading the code, it should pass (see Strengths).
- `Count.longest`'s description, "Null when a missing date leaves it open" (`schemas.py:92`), is still true but less precise than "a missing start". This is wording only.
- The calculation lines describe only the shortest reading, so a recruiter cannot see where a numeric `longest` such as 28 comes from. Years-only roles already work this way, so it is not new.
- Whether rubric hold reason 2, "Dates are missing", should make any missing date a hold even when the count is clear is the student's call, as MONTHS_1 recorded. The backend still accepts a hold with a K1 `fail` and a hold reason, so the fix does not block that reading.
- A future-dated start is clamped to the application date. This predates the fix and its lines are unchanged.

## Process gaps

None. There are no Critical or Important findings. Minor 1 is the class the new Check line (`code-review-agent.md:44`) and planning step (`PROCESS.md:20`) already cover. Applying "the bounds the known data still give" to the lower bound as well as the upper bound would have caught it.

## Verdict

Ready to proceed: phases 1 and 2 can be committed. Each MONTHS_1 finding is fixed correctly and has a test that would fail without the fix. The fixes add no Critical or Important defect. Minor 1 is a narrow follow-on to Important 1 (a role's one known month not counted on the shortest reading), and Minor 2 is a one-line plan correction. Either can go in this commit or the next one.

## What was done

- **Minor 1, fixed** in `backend/months.py`:
  - With one date missing, the shortest reading counts the known month alone, and the calculation line shows it ("2025-06 to no end date, full_time: 1 months, adds 1").
  - New test: 11 dated months plus a role starting 2026-10 with no end is a K2 pass at 12.
  - The missing-date tests were updated to the new lower bounds (7, 11 and 1).
  - `Count.longest`'s description and the dashboard's open-range wording now say "a missing start".
- **Minor 2, fixed:** the plan says `e2e/api.ts` goes in with phases 1 and 2, and phase 3 keeps only the Playwright check.
- **Count after a failed attempt:** the phase 3 review (`MONTHS_3.md`, Minor 1) asked for this. The delete moved from `begin` to `db.fail_attempt`, so a failed attempt leaves no count to show. Each attempt still counts afresh, and a decided application's count is never touched. The test is now `test_a_failed_attempt_leaves_no_count`.
- These fixes are in the phases 1 and 2 commit. The final review of phase 3's fixes reads them too.
