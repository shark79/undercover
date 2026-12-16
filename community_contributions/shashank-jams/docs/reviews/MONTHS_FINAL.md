# Code review: the last round of fixes for PLAN_MONTHS (before hand-over)

I reviewed against `docs/PLAN_MONTHS.md`, `docs/SPEC.md` (the rule that one bad application never stops the run), `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `data/screening_rubric.md` lines 18, 29 and 52. I also read the "What was done" sections of `docs/reviews/MONTHS_1.md`, `MONTHS_1_FIX.md` and `MONTHS_3.md`.

- **Diff:** `/private/tmp/claude-501/s/867049544944/scratchpad/months_all.diff`, all 1742 lines, read in three passes.
- **Files read in full:** `backend/months.py`, `backend/main.py`, `backend/db.py`, `backend/schemas.py` (lines 1-115), `backend/tests/test_months.py`, `dashboard/src/components/MonthsPanel.tsx`, `docs/STATUS.md`, `docs/PROCESS.md` and `docs/CODE_STANDARDS.md`.
- **Files read in part:** `docs/PLAN_MONTHS.md` lines 1-25 (the rest from the diff), `dashboard/src/components/ApplicationPage.tsx` lines 40-149, and the test list of `backend/tests/test_screening.py`.
- **Searched:** `labs/week2day1.ipynb`, for its imports.
- **Not opened:** `data/evals/`.

## Strengths

- **The missing-start rule is correct.** `is_open` (`backend/months.py:105`) is true only for a weighted role with no start. The longest reading is skipped only in that case (`:106`), and a pass is still judged on the shortest reading alone (`:107`). I traced these cases through `months_of` (`:47-63`):
  - **No start, end `present`:** 1 month, the application month.
  - **No start, end `2024`:** 1 month, 2024-01. The years-only clamp at `:54-57` still works, because it now tests `first` and `last`, not `role.start` and `role.end`.
  - **Start `2024`, no end:** 1 month on the shortest reading. On the longest it runs 2024-01 to the application date.
  - **Start `2025-06`, no end:** 1 month on the shortest reading, 18 on the longest.
  - **Undated coursework:** adds nothing, and it doesn't open the knock-out, because its weight is 0.
- **The known month on the shortest reading is tested in both directions.**
  - `test_the_known_month_of_a_role_with_no_end_counts_for_sure` (`test_months.py:128`) gives 11 + 1 = 12, a K2 pass.
  - `test_a_missing_end_runs_at_most_to_the_application_date` (`:114`) gives 11 to 28, a fail. I recomputed it: 2024-01 to 2024-10 is 10 months; 2025-06 to 2026-11 is 18; the known month 2025-06 adds 1 to the shortest reading.
  - Both tests would fail if the fix were reverted.
- **Moving the delete into `fail_attempt` (`backend/db.py:120`) is the root-cause fix.** I checked every writer of application status and of the `months` table:
  - The only way back to `waiting` or on to `left_for_recruiter` is `fail_attempt`. It is called from `fail_screening` (`main.py:315`, after `require_status(..., "in_progress")`), from startup recovery (`db.py:144-148`, for in-progress rows only) and from `finish_run` (`main.py:537-538`, for this run's in-progress rows only).
  - So a count lives only while an attempt is in progress or a stored screen rests on it.
  - A decided or waiting-for-sign-off application never reaches `fail_attempt`. When the screener settles an accepted screen it gets a 409, so the count behind the screen stays. `test_a_full_screen_reads_three_sections_in_one_call` asserts the count is still there after settling.
  - The delete runs in the caller's `BEGIN IMMEDIATE` transaction (rule 13).
  - `begin` (`main.py:261-272`) no longer deletes anything, and with this invariant it doesn't need to.
  - `test_a_failed_attempt_leaves_no_count` (`test_screening.py:258`) would fail without the delete, because `start()` counts first.
- **`MonthsPanel.tsx:4-10` has one branch for each shape `count_months` can return:**
  - `months` set: "N months, T needed".
  - `months` null and `longest` null: "a start date missing". This now happens only for a missing start, which matches `is_open`.
  - `months` null and `longest` set: the range.
  - Every branch names the threshold. The counts are in `mono` (`:21`), and the lines are keyed on their index (`:28-30`). The panel works out nothing itself (rule 8).
- **`docs/STATUS.md:8` now states the rule as the code has it.** It names `count_months` and the `calculate_months` endpoint, says a role with no end runs to the application date, says a knock-out is unclear only when the bounds allow both outcomes, and says a failed attempt's count is deleted. Line 12 says ten tools and line 15 says seven for the screener, which matches 3 + 7 in `agent/tools.py`.
- **The two new `docs/PROCESS.md` lines are one line each and written for the class of mistake:**
  - Line 20, under "Planning": state the bounds, plus a criterion where the missing data can't change the result.
  - Line 55, step 4 of "Improving with every review": update every `docs/` line that states a rule when a fix changes it.

## Critical

None.

## Important

None.

## Minor

1. **Four lines still say a missing start makes a knock-out "the other roles don't pass" unclear. Since the known-month fix, the missing-start role's own known month counts too.**
   - **Where:** `backend/months.py:10`, `docs/PLAN_MONTHS.md:10`, `docs/STATUS.md:8` ("a role with no start leaves a knock-out the other roles don't pass unclear, so a hold"), and the test name at `backend/tests/test_months.py:99`.
   - **Defect:** before MONTHS_1_FIX Minor 1, a role with no start counted 0 on the shortest reading, so "the other roles" was exact. Now `months_of` counts its end month (`months.py:47-48`). The result is unclear only when the shortest count, including that month, misses the threshold.
   - **Scenario:** the application is dated 2026-11. The K2 roles are an AI role from 2025-01 to 2025-11 (11 months) and an AI role with no start and an end of 2026-10.
     - The other roles give 11, under 12, so STATUS predicts unclear and a hold.
     - `count_months` returns a pass with `months == 12`. `submit_screen` then refuses an unclear K2 ("K2 is pass from the months count, not unclear").
     - A coding agent or a recruiter who works from STATUS would expect the wrong result.
   - **Why Minor:** it only matters within one month (half a month for part-time) of the threshold, and the code is right.
   - **Fix:** in all four places, say "a knock-out its sure months don't reach", or "the shortest count doesn't pass". This is the class `PROCESS.md:55` (step 4) now covers. Optionally, add a test where a missing start's known month makes it a pass, to mirror `test_months.py:128`.
   - `PLAN_MONTHS.md:35` ("`Count.longest` is null when a missing date leaves it open") can be narrowed to "a missing start" in the same edit, as `schemas.py:93` already says.

2. **The plan's "Where each rule is enforced" table (`docs/PLAN_MONTHS.md:15-21`) has no row for "a failed attempt leaves no count, so each attempt counts afresh".**
   - That rule is now enforced in `db.fail_attempt` (`backend/db.py:120`). The only places that say so are STATUS and a success criterion on `PLAN_MONTHS.md:43`.
   - **Fix:** add the row `| A failed attempt leaves no count; each attempt counts afresh | db.fail_attempt |`.

## Review questions (`docs/PROCESS.md`)

- **Where is each business rule enforced?**
  - Counting, the bounds and missing dates: `backend/months.py:43-121`.
  - Counting needs the application in progress: `main.py:354`.
  - A screen needs a count, and K1 and K2 must equal it: `main.py:113-119`.
  - An unclear knock-out is a hold: `main.py:130-131`.
  - A failed attempt leaves no count: `db.py:120`.
  - Nothing deterministic is in a tool (`agent/tools.py` only picks K1 and K2 from the reply), the prompt (`screen.md` lists the input only) or the dashboard (`MonthsPanel.tsx` only picks a wording from which fields are null).
- **For each failure that must not spread, what happens when each call fails, and is it tested?**
  - A malformed count, the same failure twice: `test_run_queue.py:168`, in a run, with the next application decided and the run finished.
  - The backend down during a count: `test_run_queue.py:192` in a run, and `test_screener.py` outside one.
  - A K1 that differs from the count is fed back and corrected: `test_screener.py`, `test_a_k1_that_differs_from_the_count_is_refused_and_corrected`.
  - The moved delete adds no failure path. It runs inside the existing `fail_attempt` transaction, and if that fails it rolls back with the status update.
- **Is any logic, wording, limit or backend path written twice? Is error text matched as a string?**
  - The thresholds and weights are only in `months.py:16-24`, and the path only in `agent/api.py`.
  - `ROLES` in `agent/tests/stubs.py` and `e2e/api.ts` is test data.
  - Only tests match error text.
- **Do the agent's tools sit in one module, apart from the harness?** Yes: `agent/tools.py`, unchanged in this round.
- **Are the agent's instructions a goal, inputs and a definition of done, with no backend rule restated?** Yes. `screen.md` has one input line, and nothing on missing dates or the check.
- **Does anything act on more than it owns?** No. `fail_attempt` deletes only the count of the application it fails, and every caller fails only in-progress rows. A decided application's count is never touched.

## CODE_STANDARDS rules

- **Rule 4:** no new guard. The fix reuses the existing boundaries.
- **Rule 6:** `Count.longest: number | null` in TypeScript matches the backend, and there is no `any`.
- **Rule 8:** the rules stay in the backend, and the dashboard only displays them.
- **Rule 10:** the delete is written once, in the shared `fail_attempt`, not in each of its three callers.
- **Rule 13:** the delete runs under the caller's `BEGIN IMMEDIATE` lock.
- **Rules 1-3, 5, 7, 9, 11 and 12:** met, or not touched by this round.

## Earlier findings

- **MONTHS_1 Important 1** (a missing end treated as unbounded): fixed (`months.py:48, 105`), tested at `test_months.py:114` and `:123`.
- **MONTHS_1 Minor 1** (a count surviving into the next attempt): fixed. The delete is now in `fail_attempt`, which still guarantees a fresh count on the next attempt, since every path back to `waiting` goes through it. Tested at `test_screening.py:258`.
- **MONTHS_1 Minor 2** (the benchmark test passing for the wrong reason): fixed (`scripts/test_benchmark.py`: counts first, `tool_calls == 3`, `decision == "approve"`).
- **MONTHS_1 Minor 3** (the backend-down test not run inside a run): fixed (`test_run_queue.py:192`).
- **MONTHS_1 Minor 4** (staged docs and working tree disagreed): fixed.
- **MONTHS_1_FIX Minor 1** (the known month not counted on the shortest reading): fixed (`months.py:47-48`), tested at `test_months.py:128`. Its wording knock-on is Minor 1 above.
- **MONTHS_1_FIX Minor 2** (the plan put `e2e/api.ts` in phase 3): fixed. Phase 3's line says `playAgent` already counts from phases 1 and 2.
- **MONTHS_3 Important 1** (STATUS stated the old rule): fixed (`STATUS.md:8`), apart from the "other roles" wording in Minor 1 above.
- **MONTHS_3 Minor 1** (the panel showing a failed attempt's count): fixed through `db.py:120`. The page shows no panel when `months` is null (`ApplicationPage.tsx:137`, tested in `ApplicationPage.test.tsx`).
- **MONTHS_3 Minor 2** (no threshold on the range): fixed (`MonthsPanel.tsx:5-9`), tested in `MonthsPanel.test.tsx`.
- **MONTHS_3 Minor 3** (duplicate keys): fixed (`MonthsPanel.tsx:28-30`).
- **MONTHS_3 Minor 4** (counts not in mono): fixed (`MonthsPanel.tsx:21`).
- **MONTHS_3 process gap:** added as `PROCESS.md:55`.
- **The MONTHS_1 process gaps:** the Check line is in `code-review-agent.md:44` and the planning step in `PROCESS.md:20`.

## Declined to judge

- **`labs/week2day1.ipynb` is not in the diff file.** A search shows it already imports `Role` and `count_months` from `backend`, as the plan says. I did not review the notebook further.
- **A role with no start and an end of `present` is sure of the application month.** That is a reasonable reading of "present", but the rubric doesn't spell it out.
- **The panel also shows while an attempt is in progress,** since the page polls. That is a display choice, and the count is live.
- **A future-dated start is clamped to the application date.** This predates the build.
- **"1 months" in the calculation lines.** Wording only, and it predates the build.
- **Whether an undated role should count for nothing rather than make the knock-out unclear.** That is the student's call, already recorded in MONTHS_1.
- **I can't run the checks.** The caller reports `npm run check` green.
- **Phase 4, the live check, is unchecked.** It is paid and waits for the student's go.

## Process gaps

None. There are no Critical or Important findings. Minor 1 is the class the new step 4 (`PROCESS.md:55`) covers: the known-month fix changed the rule, and the old wording "the other roles don't pass" was not searched for.

## Verdict

Ready to hand over. Every fix from MONTHS_1, MONTHS_1_FIX and MONTHS_3 landed correctly, and each has a test that would fail without it.

- **`backend/months.py`:** a role with one date missing counts its known month on the shortest reading, and only a weighted missing start leaves `longest` open.
- **The delete:** it moved to `db.fail_attempt`, which every path out of an attempt goes through, and it never touches a decided application's count.
- **`MonthsPanel.tsx`:** it matches every shape the backend returns.
- **`docs/STATUS.md` and the two `docs/PROCESS.md` lines:** both correct.

The two Minor items are doc wording and one plan table row. They can go in the hand-over commit or the next one.

## What was done

- **Minor 1, fixed:** "the other roles don't pass" now reads "its sure months don't reach" in `backend/months.py`'s docstring, `docs/STATUS.md`, the plan's design note and success criterion, and the test name. The plan says `Count.longest` is null for a missing start. The optional mirror test was not added: the known-month rule has its test (`test_the_known_month_of_a_role_with_no_end_counts_for_sure`), and a missing start's end month goes through the same `first`/`last` path.
- **Minor 2, fixed:** the plan's rule table has the row "A failed attempt leaves no count; each attempt counts afresh | `db.fail_attempt`".
