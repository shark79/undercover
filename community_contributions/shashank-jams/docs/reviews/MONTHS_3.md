# Code review: PLAN_MONTHS phase 3 (the dashboard's MonthsPanel, the Playwright check, docs/STATUS.md)

I reviewed against `docs/PLAN_MONTHS.md` phase 3, `docs/SPEC.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md`, `docs/BRAND.md`, `docs/TECH_STACK.md` and `docs/reviews/MONTHS_1.md`. The diff was `/private/tmp/claude-501/s/867049544944/scratchpad/months_3.diff`. I read every file it touches in full, plus `dashboard/src/components/ScreenPanel.tsx`, `dashboard/src/format.ts`, `dashboard/src/styles.css` (the outcome and row classes), `e2e/api.ts`, and the current `backend/months.py`, `backend/schemas.py` (`Count`, `Months`, `Application`), `backend/main.py` (`months_for`, `refusal`, `begin`, `calculate_months`) and `backend/db.py` (`fail_attempt`, the `months` table). I did not open `data/evals/`.

## Strengths

- The TypeScript `Count` matches the backend's `Count` field for field (`dashboard/src/types.ts:45-52` and `backend/schemas.py:85-95`), and so does `Outcome` (`types.ts:8` and `schemas.py:15`). `Months` leaves out `roles`, which the panel doesn't use, and that is harmless.
- The panel works out nothing itself (rule 8). The threshold, the result and the bounds all come from the backend's record. `counted()` (`MonthsPanel.tsx:6-12`) only picks a wording from which fields are null, and its three branches match the three shapes `count_months` can return:
  - `months` set, for a pass or a fail.
  - `months` null with `longest` set: unclear within bounds, from a years-only date or a missing end.
  - `months` null with `longest` null: a missing start (`months.py:104-113`).
- A JSON `38.0` from Python renders as "38", and half months as "37.5", so numbers show without stray decimals.
- The panel adds no fetch, so `api.ts` is still the only client (rule 9). It reuses `knockoutNames` and the existing `outcome pass|fail|unclear` classes (`styles.css:255-263`), and repeats nothing (rule 10).
- Each phase 3 criterion has a check:
  - vitest covers a pass (`MonthsPanel.test.tsx:8`), both kinds of unclear (`:23`), "nothing with no count" (`ApplicationPage.test.tsx:48`, through the `months: null` default) and the panel on the page (`:57`).
  - Playwright checks the panel against the real backend's line format (`e2e/dashboard.spec.ts:27-30`). That substring check confirms the count goes through the real endpoint and back, with both K1 and K2 listing the role.

## Critical

None.

## Important

1. **`docs/STATUS.md` states the missing-date rule as it was before the MONTHS_1 fix.** (`docs/STATUS.md:8`)
   - **Defect:** the line says "A role with a missing date leaves a knock-out the dated roles don't pass unclear, so a hold." After MONTHS_1 Important 1, only a missing start leaves a knock-out open (`backend/months.py:104`). A role with a start and no end runs at most to the application date (`months.py:42-47`), so it can give a clear fail. The same line also says K1 and K2 are "worked out by `calculate_months` (`backend/months.py` ...)". The function in `months.py` is `count_months`; `calculate_months` is the endpoint in `main.py:350`.
   - **Failure scenario:** `AGENTS.md` makes every coding agent read `docs/STATUS.md` before it builds. The next one learns that any missing date makes the knock-out unclear, the exact behaviour Important 1 removed. It could put it back, or "correct" the test `a missing end that can't reach 36 ... is a fail` to match the doc. A recruiter reading STATUS would also expect a hold where the backend now gives a reject.
   - **Fix:** reword to, for example: "K1 and K2 are counted by `count_months` (`backend/months.py`, rubric section 3) through `calculate_months` ... A role with no end runs at most to the application date. A role with no start leaves a knock-out that the other roles don't pass unclear, so a hold. A knock-out is unclear only when the known bounds allow both a pass and a fail. Each attempt counts afresh."

## Minor

1. **The panel shows a failed attempt's count as if it were the record.** (`dashboard/src/components/ApplicationPage.tsx:137`, `backend/db.py:117-126`)
   - **Defect:** `begin` deletes the count (`main.py:271`), but `fail_attempt` doesn't. An application that is back in the queue or left for a recruiter keeps the failed attempt's count, with no screen. The page then shows "Months counted" under "Back in the queue (attempt 1 of 2)", with nothing saying the count came from the failed attempt.
   - **Failure scenario:** attempt 1 labels a coursework project as `full_time` engineering and then times out. The recruiter opens the application, which is left for them after two failures, and sees K1 "pass" from labels no accepted screen rests on.
   - **Fix:** choose one of these, and add one vitest case either way:
     - Delete the count in `fail_attempt` as well. This is one line in the backend, so the record holds a count only while an attempt is live or a screen rests on it.
     - Keep the count, and render the panel with a heading such as "Months counted in the last attempt" when `app.screen` is null.

2. **The unclear range leaves out the threshold.** (`MonthsPanel.tsx:11`)
   - **Defect:** a pass or fail reads "38 months, 36 needed", but an unclear knock-out reads "30 to 42 months" and a missing start reads "at least 6 months, a date missing". Neither names the 36 or 12 the range sits across. The plan asks for "the months against the threshold ... or the range when unclear". The range is the case where a recruiter most needs the threshold to see why it is unclear.
   - **Fix:** append `, ${String(count.threshold)} needed` in both branches, and update the two expected strings in `MonthsPanel.test.tsx:33-34`.

3. **The calculation lines use their own text as the React key.** (`MonthsPanel.tsx:130-131`)
   - **Defect:** two roles with the same title, dates and kind give identical lines (`months.py:63-72`). Two undated roles with the same title are the likeliest case: "Software Engineer, no start date, full_time: not counted". React then warns about duplicate keys, and the page re-renders every 2 seconds while the application is in progress (`ApplicationPage.tsx:56-65`).
   - **Fix:** key on the index (`calculation.map((line, i) => <li key={i} ...>)`). The list is rebuilt from the backend each time and never reordered.

4. **The month counts are not set in IBM Plex Mono.** (`MonthsPanel.tsx:123`)
   - **Defect:** `docs/BRAND.md` says "Code, numbers and identifiers: IBM Plex Mono", and `ScreenPanel.tsx:38` puts "3 of 5" in `mono`. The `<span>{counted(...)}</span>` holding "38 months, 36 needed" is not.
   - **Fix:** `className="mono"` on that span.

## Review questions (`docs/PROCESS.md`)

- **Where is each business rule enforced?** Counting, thresholds and results are in `backend/months.py:15, 94-120`. The K1/K2 check is in `main.py:113-119`. The dashboard only displays them (`MonthsPanel.tsx:6-12`), and nothing deterministic is in the dashboard.
- **For each failure that must not spread, what happens when each call fails, and is it tested?** This phase adds no call on the run's path. A failed `getApplication` already goes to `ErrorMessage` (`ApplicationPage.tsx:45-47, 67`). Failure paths for phases 1 and 2 are covered in MONTHS_1.
- **Is any logic, wording, limit or backend path written twice? Is error text matched as a string?** No:
  - Thresholds come from `count.threshold` and names from `knockoutNames`.
  - No new path is built.
  - The `ROLES` fixture in `e2e/api.ts:44-53` is test data.
  - No error text is matched.
- **Do the agent's tools sit in one module, apart from the harness?** Not touched in this phase. Still yes (`agent/tools.py`).
- **Are the agent's instructions a goal, inputs and a definition of done, with no backend rule restated?** Not touched in this phase.
- **Does anything act on more than it owns?** No writes in this phase. On display, see Minor 1: a failed attempt's count is shown after that attempt ended.

## CODE_STANDARDS rules

- **Rule 6:** met. Strict types and no `any`. `"unclear" as const` in the test narrows to `Outcome`.
- **Rules 8, 9 and 10:** met (see above).
- **Rules 1 and 2:** met. One small component, one comment-free helper.
- **Rules 3, 4, 5, 7, 11, 12 and 13:** not touched by this phase.

## Earlier findings (`docs/reviews/MONTHS_1.md`)

- Important 1 (a missing end treated as unbounded): fixed in the code (`months.py:42-47, 104`). `docs/STATUS.md:8` still describes the old rule (Important 1 above).
- Minor 1 (a count survives a failed attempt into the next one): fixed for the next attempt (`main.py:271`). The display side remains (Minor 1 above).
- Minor 2 (the benchmark's malformed-call test): fixed, per that review's "What was done". Not in this diff.
- Minor 3 (the backend-down test inside a run): fixed, per "What was done". Not in this diff.
- Minor 4 (staged docs and working tree disagreed): fixed. `STATUS.md` and the dashboard changes are in this phase's diff, as planned.

## Declined to judge

- The plan's "`docs/TECH_STACK.md` updated: ten tools, seven of them the screener's": `TECH_STACK.md` lists no tool counts or tool names, so it has nothing to update. The plan line is moot rather than missed.
- Whether a count from a failed attempt should be kept at all for a recruiter taking over. That is a product choice; Minor 1 gives both options.
- Dark-mode contrast of the `outcome unclear` amber on the new panel: it reuses the existing classes, and I can't render the page.
- A browser check through the Playwright MCP server: I can't run tools beyond reading. The caller reports Playwright as 9 passed.
- Phase 4 (the live, paid check), as the plan says.
- That the `count()` fixture's line (`test-data.ts:163`) leaves out the role kind the backend writes. The panel passes lines through as they are, so the tests are still sound.

## Process gaps

- **Important 1:** the existing Check line "Docs: do `docs/STATUS.md` and the commands it lists match the code?" covers it, but it only caught the mismatch one stage late. The STATUS text was written before the MONTHS_1 fix changed the rule. Proposed step for `docs/PROCESS.md` "Improving with every review": "When a fix changes how a rule behaves, update every line in `docs/` that states the rule (the plan and `docs/STATUS.md`) in the same fix; search `docs/` for the old wording."

## Verdict

Ready to proceed once Important 1 is fixed. That fix is one reworded line in `docs/STATUS.md:8`. The dashboard code matches what the backend returns in every shape `count_months` produces. It follows rules 6 and 8 to 10, and it has the vitest and Playwright checks the plan asks for. The Minor items are small and can go in the same round. Minor 2 (the threshold on the unclear range) is the one I'd most like a recruiter to have.

## What was done

- **Important 1, fixed:** `docs/STATUS.md` now names `count_months` through `calculate_months`. It says a role with no end runs at most to the application date, and only a missing start leaves a knock-out open. A knock-out is unclear only when the known bounds allow both outcomes, and a failed attempt leaves no count.
- **Minor 1, fixed** by the first option: `db.fail_attempt` deletes the count (moved from `begin`), so a back-in-the-queue or left-for-a-recruiter application shows no panel. Tested in the backend (`test_a_failed_attempt_leaves_no_count`). A vitest case was not needed: with `months` null, the page shows no panel, which the unscreened-application test already checks.
- **Minor 2, fixed:** both unclear wordings name the threshold ("30 to 42 months, 36 needed"; "at least 6 months, a start date missing, 36 needed").
- **Minor 3, fixed:** the calculation lines are keyed on their index.
- **Minor 4, fixed:** the month counts are in `mono`.
- **Process gap:** step 4 in `docs/PROCESS.md`'s "Improving with every review" says that when a fix changes how a rule behaves, every line in `docs/` that states it gets updated in the same fix.
- **The TECH_STACK line:** the plan now says `docs/TECH_STACK.md` names no tools, so it needs no change.
