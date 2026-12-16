# Code review: PLAN_MONTHS phases 1 and 2 (the backend counts and checks K1/K2 months; the screener's `calculate_months` tool)

Reviewed against `docs/PLAN_MONTHS.md` (working-tree version), `docs/SPEC.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md`, `data/screening_rubric.md` sections 2, 3, 5 and 8, and the earlier `docs/reviews/W2D1_LAB_*.md`. Diff: `/private/tmp/claude-501/s/867049544944/scratchpad/months_1.diff`. I read every file it touches in full, plus `agent/screener.py`, `agent/feedback.py`, `agent/forced.py`, `backend/db.py`, `scripts/benchmark.py` and `conftest.py`. I did not open `data/evals/`.

## Strengths

- `Role` and `Count` now exist once, in `backend/schemas.py:54-95`. `backend/months.py`, `agent/tools.py:17` and the lab notebook all import them from there, so the counting rule and its input shape are not written twice (rule 10).
- `submit_screen` reads the count in the same `BEGIN IMMEDIATE` transaction that checks and writes the screen (`backend/main.py:368-388`). `calculate_months` refuses with 409 unless the application is in progress (`main.py:354`). Together these mean the stored count is always the one the accepted screen was checked against. If a recount and a submit run in parallel in one model turn, either the submit sees the new count or the recount is refused because the application is no longer in progress.
- The K1/K2 check sits next to the K4 check (`worked_out`, `main.py:105-120`). K4 is checked first, so the existing K4 refusal tests still fail for the reason they name.
- Undated coursework does not leave a knock-out open: `WEIGHT[r.kind]` in `months.py:100-102`, tested at `test_months.py:112`.
- Every failure path in the plan has a stub-model test, and the in-run malformed-count test (`test_run_queue.py:168`) checks that the next application is still decided and the run finishes.

## Critical

None.

## Important

1. **A role with a known start and a missing end is treated as unbounded, so a certain K1 or K2 fail comes back "unclear". The backend then refuses the correct reject.** (`backend/months.py:100-109`, and the design in `docs/PLAN_MONTHS.md:10`)
   - **Defect:** `is_open` is true for any weighted role whose start or end is null, and then `longest = None` forces `unclear` whenever `shortest < threshold`. But a role with a known start cannot run past the application date. Its longest possible length is start to `today`, which `month_of` already uses for "present". Only a missing start is really unbounded.
   - **Scenario:** the application is dated 2026-11. The roles are engineering 2024-01 to 2024-10 (10 months) and engineering 2025-06 to null. At most this is 10 + 18 = 28 months, under 36, so K1 is a clear fail. `count_months` returns `unclear`. The screener submits K1 `fail` with a reject and gets "K1 is unclear from the months count, not fail" (`main.py:119`). It is then pushed into a hold by "An unclear knock-out is a hold" (`main.py:130`). This breaks the rubric's "A clear case is never held: ... a clear failure rejected" (`screening_rubric.md:18`), and the hold reason applies only when missing dates "leave a knock-out unjudgeable" (`:29`, `:52`). The backend refuses the right answer and forces the wrong one, which is worse than a model mistake.
   - **Fix:** in the longest reading, read a null end as "present". Keep only a null start (with a weighted kind) as open, for example `is_open = any(r.start is None and WEIGHT[r.kind] for r in group)`. Let `months_of(role, longest=True, ...)` use `today` for `end is None`. The shortest reading can keep counting such a role as 0. Update `PLAN_MONTHS.md:10` ("An undated role ... leaves the longest count open") to say this. Add one test: known start, null end, where even the longest reading misses the threshold, gives `fail` with a numeric `longest`.

## Minor

1. **A count survives a failed attempt, so the next attempt can pass the "a screen needs a count" check on labels it never made.** (`backend/db.py:117-126`, `backend/main.py:261-272`)
   - **Defect:** `fail_attempt` and `begin` leave the `months` row in place.
   - **Scenario:** attempt 1 counts and then times out. Attempt 2's fresh screener never calls `calculate_months`. Its screen is checked against attempt 1's labels, and the dashboard shows those labels as the record behind attempt 2's decision. The record stays internally consistent (the screen matches the stored count), which is why this is Minor.
   - **Fix:** `DELETE FROM months WHERE application_id = ?` in `begin`, plus one assertion in `test_fail_twice_leaves_it_for_a_recruiter` that `months` is null after a restart.

2. **`scripts/test_benchmark.py:48-66` (`test_a_malformed_call_is_counted_in_the_row`) now passes for a different reason.** It never counts, so its `submit_screen` is refused with "no months count". The row now holds a refusal and no screen, and the test still passes because it asserts only `tool_calls` and `tool_errors`. The plan says the stub scripts "count before they submit" (`PLAN_MONTHS.md:54`). **Fix:** put `counting()` first and expect `tool_calls == 3`, or assert `refusals == 0` and `decision == "approve"`.

3. **The backend-down test is not run inside a run.** `test_a_count_with_the_backend_down_fails_the_attempt` (`agent/tests/test_screener.py:447`) checks the report line and `waiting`. The plan's criterion is "does not stop the run" (`PLAN_MONTHS.md:60`). The path is the same `try_screen` guard (`screener.py:76-82`) that `test_run_queue.py:168` already covers in a run, so the risk is low. **Fix if wanted:** in a run, patch `api.calculate_months` to raise only the first time, then assert the second application is decided and the run is finished.

4. **The staged docs and the working tree disagree.** The staged `docs/PLAN_MONTHS.md` lacks the working tree's line 80 ("Phases 1 and 2 are reviewed and committed together ..."). `docs/STATUS.md` is not in the diff, but in the working tree it says the months tool is built and that the application page shows "the months counted for K1 and K2" (`STATUS.md:3`, `:20`). That is phase 3 work, not built yet. Re-stage the plan. Commit the STATUS.md wording with phase 3, or reword it for this commit.

## Review questions (`docs/PROCESS.md`)

- **Where is each business rule enforced?**
  - Counting by rubric section 3: `backend/months.py:90-118`.
  - Counting needs the application in progress: `main.py:354`.
  - A screen needs a count, and K1/K2 must equal it: `main.py:113-119`.
  - An unclear knock-out is a hold: `main.py:130`.
  - The tool adds no rule (`agent/tools.py:82-90`, which only picks K1/K2 out of the reply), and the prompt states none (`screen.md:9`). Nothing deterministic is left only in a tool or a prompt.
- **For each failure that must not spread, what happens when each call fails, and is it tested?**
  - A malformed role is caught by the tool schema in `feedback.py:57-59`. Tested at `test_screener.py:425`. The same failure twice raises `RepeatedFailure`, which `try_screen` (`screener.py:80`) catches, and then `settle` runs. Tested at `test_screener.py:435` and, in a run, `test_run_queue.py:168`.
  - The backend's 422 for a role can't be reached through the tool, because the tool validates against the same `Role`.
  - A 409 (not in progress) becomes `Refused`, which the generic `feedback.py:63` handles. There is no specific test, and no branch depends on its status code.
  - Backend down: `ConnectError` reaches `try_screen`. Tested at `test_screener.py:447`, outside a run (Minor 3).
  - A K1 that differs from the count is fed back and corrected. Tested at `test_screener.py:406`.
  - Cleanup and reporting are unchanged.
- **Is anything written twice? Is error text matched as a string?** `Role` and `Count` are defined once (`schemas.py`). The path exists once (`agent/api.py:108-112`). The thresholds exist only in `months.py:15`. Only tests match error text. `MALFORMED` and `REFUSAL` are the existing constants.
- **Do the agent's tools sit in one module, apart from the harness?** Yes, `agent/tools.py:82-90` and `:137`.
- **Are the agent's instructions a goal, inputs and a definition of done, with no backend rule restated?** Yes. `screen.md:9` lists an input only, and the existing `:12` covers the backend's checks.
- **Does anything act on more than it owns?** A stale count from a failed attempt checks the next attempt's screen (Minor 1). A recount after the screen is refused (`main.py:354`).

## CODE_STANDARDS rules

- Rules 4, 8, 9, 10, 11, 12 and 13 are met by the changed code (see above). `db.connection()` takes the lock in `calculate_months` (`main.py:352`).
- Rules 1, 2, 3, 5, 6 and 7 are met: nothing new is protected and nothing is over-guarded.

## Earlier findings (W2D1 lab reviews, on the moved module)

- LAB_1 Important 1 (a date pattern on `Role`): still fixed (`schemas.py:51`, `:58-65`). Tested at `test_months.py:89-96` and, through the endpoint, `test_screening.py:254`.
- LAB_1 Minor 2 (a same-year years-only role counted 0): still fixed (`months.py:48-52`). Tested at `test_months.py:79`.
- LAB_1 Minor 3 (K2 counted only engineering roles): still fixed (`months.py:95`). Tested at `test_months.py:84`.
- LAB_1 Minor 4 (no test that the higher weight wins on an overlap): fixed. Tested at `test_months.py:69`.
- LAB_2 Minor 1 (the refusal test couldn't tell which pattern refused): fixed. Each test now breaks one field.
- LAB_2 Minor 2 (`application_date` as a plain str from the model): no longer applies. The date now comes from the backend's `submitted_on` (`main.py:355`).
- The other LAB_1 to LAB_4 findings are on the notebook or the write-up, which this stage does not change beyond imports and one sentence.

## Declined to judge

- A future-dated start is clamped to the application date and counts 1 month (`months.py:34`). The lines are unchanged since the lab, so this is a pre-existing issue.
- A known start with a null end counts 0 on the shortest reading, though at least 1 month is certain. It is immaterial to any result once Important 1 is fixed.
- The rubric's K1 wording "dated engineering roles" could mean undated roles simply don't count (a fail rather than unclear). The plan chose unclear, citing hold reason 2. That is the student's call.
- The e2e `playAgent` will be refused until phase 3 updates `e2e/api.ts`, as the caller noted.
- The dashboard `types.ts` and `MonthsPanel` belong to phase 3.
- A rerun of the lab notebook now uses the product's `Role`, with nullable dates. The lab is finished, and `WEEK2DAY1.md` says the file moved.
- Live model labelling quality belongs to phase 4 (paid).

## Process gaps

- **Important 1:** no rule or question covers it. Proposed "Check" line for `.claude/agents/code-review-agent.md`: "For a rule that turns missing or uncertain input into unclear (a hold), check that it is unclear only when the known bounds still allow both outcomes, and that a test has a missing value that cannot change the result giving a clear pass or fail." Proposed planning step for `docs/PROCESS.md` "Planning": "When a rule maps missing data to unclear, state the bounds the known data still give, and add a success criterion where the missing data cannot change the result."

## Verdict

Not ready to commit as is. Fix Important 1 in `backend/months.py` and correct its line in `docs/PLAN_MONTHS.md`. Without the fix, the backend refuses a correct reject and forces a hold that the rubric forbids, for a role with a start date and no end. The Minor items are small and can go in the same round. Everything else in phases 1 and 2 matches the plan, follows the code standards, and has the stub-model tests the plan asks for.

## What was done

- **Important 1, fixed** in `backend/months.py`:
  - On the longest reading, a role with no end runs to the application date.
  - Only a weighted role with no start leaves the count open.
  - Tests: a missing end that can't reach 36 even to the application date is a fail (10 to 28 months), and one that could reach the threshold is unclear.
  - The plan's missing-dates design now says a knock-out is unclear only when the known bounds allow both outcomes.
- **Minor 1, fixed:** `begin` deletes the count, so each attempt counts afresh. Tested in `test_a_new_attempt_starts_with_no_count`.
- **Minor 2, fixed:** the benchmark's malformed-call test counts first, and expects 3 calls and an approve.
- **Minor 3, fixed:** an in-run test (`test_a_count_with_the_backend_down_fails_one_attempt_and_the_run_goes_on`) makes the backend fail the first count. The second application is decided, the first is retried and decided, and the run finishes.
- **Minor 4, fixed:** the plan was re-staged. The phases 1 and 2 commit leaves out the STATUS, dashboard and Playwright assertion changes, which go in with phase 3. It keeps `e2e/api.ts`'s count, so the end-to-end tests stay green between the commits.
- **Process gaps:** the Check line went into `.claude/agents/code-review-agent.md`, and the planning step into `docs/PROCESS.md`'s "Planning".
- **Left for the student:** whether an undated role should count for nothing (a fail) rather than make the knock-out unclear. The plan keeps unclear, following the rubric's hold reason for missing dates.
