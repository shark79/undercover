# Review: SWARM_5, Phase 5 of docs/PLAN_SWARM.md (the scoreboard)

**Stage:** the `#/scoreboard` ScoreboardPage with StartEvaluationForm, and the evaluations newest first with every measure, polled while one is running. The `#/scoreboard/<run_id>` EvaluationPage, with the recruiter's decision beside the agent's and the misses marked. EvaluationFacts, shared by both pages. The `useStart` hook, shared with StartDispatchForm. The copy's ApplicationPage without the sign-off form. The header link. The types, api and format additions. `e2e/evaluation.spec.ts`, and `playAgent`'s run id.

**Reviewed against:** `docs/PLAN_SWARM.md` Phase 5 and its departures, `docs/SWARM.md` items 5 and 6, `docs/BRAND.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` "Reviewing", and `docs/reviews/SWARM_*.md`.

**How:**
- I loaded `superpowers:requesting-code-review` and followed its `code-reviewer.md` template.
- I read the whole diff (`/private/tmp/claude-501/s/867049544944/scratchpad/phase5.diff`), then these files in place: `ApplicationPage.tsx`, `ReleasePanel.tsx`, `SignOffPanel.tsx` and `QueuePage.tsx`, plus `styles.css` where it touches amber.
- On the backend I read `backend/evaluations.py`, `backend/schemas.py:340-376`, `backend/main.py:66-72` and `:796-836`, and `backend/scoring.py`'s `CHECKS` and `mistake_cost`.
- I took the check results from the caller: `npm run check` with `.env` moved away gave pytest 363, vitest 78 and Playwright 15, exit 0. I can't run it myself.

## Strengths

- **The dashboard computes nothing.**
  - Every measure on both pages is the backend's own field, put through a formatter only (`EvaluationFacts.tsx:10-40`). There is no client total, average or ratio.
  - A miss is marked from `row.misses.length > 0`, which is the backend's list from `scoring.CHECKS` and `"no screen"` (`evaluations.py:74-78`). The client doesn't check the key again.
  - `missLabels` has exactly the backend's five strings, and falls back to the raw string for any new one.
- **The copy page hides the sign-off form from the backend's `copy_of` alone** (`ApplicationPage.tsx:138`). `copy_of` is served by `main.py:214`. The test would fail without the guard: it stubs recruiters and a reject waiting for sign-off, and asserts that the "Sign off this rejection" legend and the "Sign off" button are both absent.
- **Rule 8 holds in the start form.** There is no N limit, Size is whole or tiny with no count, and N is sent as typed. The 422 message comes from the backend's readable `AT_ONCE_MESSAGE` handler (`main.py:66-72`), which already covers `/api/evaluations`.
- **API logic stays in `api.ts`.** The only paths built elsewhere are hash routes.
- **The polling ends in the normal cases, and the tests prove it.**
  - Both timers are cleared on unmount and when their condition flips.
  - ScoreboardPage's two polling tests count the fetches after the condition clears.
  - The after-a-start test would fail if `startedAfter` were removed, because a finished list never polls.
- **The e2e spec checks "undecided counts as hold" end to end.** `straight_through` is 20.0%: one approve out of five, with four unscreened copies counted as holds. It also checks five rows, four "No screen" marks, and the link from a row to its copy's page.
- **Misses aren't shown by colour alone.** Each missed row names its checks ("Decision, Score band"). The tables use `<th>` headers, and every copy and every evaluation is a real link.
- **Both components are small.** EvaluationPage is 128 lines, with its `Row` split out, and ScoreboardPage is 83.

## Critical

None.

## Important

None.

## Minor

1. **`dashboard/src/components/ScoreboardPage.tsx:14-47`: the "poll after a start until a newer run appears" logic is copied from `QueuePage.tsx:18-52` (rule 10: "Write each piece of logic once").**
   - **Defect:**
     - The `startedAfter` state carries the same comment.
     - The functional clear `after && (latest?.run_id ?? null) !== after.id ? undefined : after` is the same.
     - The `setInterval`/`clearInterval` effect on `POLL_MS = 2000` is the same, and appears again in `EvaluationPage.tsx:81-90` and `ApplicationPage.tsx:55-65`.
     - The builder pulled `useStart` out under rule 10 for the forms, but not this logic, which is larger.
   - **Failure scenario:** a fix to one page's polling, such as Minor 2's, is made in one copy and missed in the others.
   - **Fix:** a `usePoll(refresh, active)` hook for the interval. Optionally also a `useStartedAfter(latestId)` that returns `[pending, markStarted]` for the queue and scoreboard pages.

2. **`ScoreboardPage.tsx:18-20, 36-38`: after an accepted start that never creates a run, the page polls every 2 seconds for as long as it stays open, and says nothing.**
   - **Defect:** `startedAfter` is cleared only when a different newest `run_id` comes back.
   - **Failure scenario:**
     - The agent's service answers at once, then creates the run in the background (`agent/service.py:64-78`).
     - If that creation fails, `evaluate_and_log` logs the error and releases the lock. No evaluation ever appears.
     - The page keeps fetching `GET /evaluations` every 2 seconds and shows no message.
     - That GET rescores every evaluation on each call (`main.py:811-818`). `e2e/evaluation.spec.ts`'s first test leaves the page in exactly this state, because the stand-in creates nothing.
     - The queue page has the same pattern. SWARM_3 judged its polling as ending, without this path.
   - **Fix:** clear `startedAfter` after a bounded number of polls, for example 15 (30 seconds), and show "The evaluation hasn't appeared yet; see the agent's log". Add a vitest with fake timers asserting that polling stops. Make the fix once, in the shared hook from Minor 1.

3. **`dashboard/src/components/EvaluationFacts.tsx:12-35`: three labels don't say what the backend's field means, so the page reads inconsistently.**
   - **"Decision accuracy" (`:12-15`):** the backend counts an undecided copy as a hold (`evaluations.py:146-147`). On the evaluation page, a copy the recruiter held but the agent never screened shows "No decision", is tinted as a miss ("No screen") and costs $0.00. Yet it counts as right in decision accuracy, and the page gives no hint why.
   - **"Seconds" (`:29`):** this is the run's wall time, from the first start to the last finish. Placed next to "Seconds per application", it reads like a sum of the applications' times.
   - **"Model cost per application" and "Seconds per application" use different denominators.**
     - Cost per application divides by every copy (`evaluations.py:154`).
     - Seconds per application and Slowest cover only worked copies (`:156-157`).
     - On a stopped evaluation that worked 1 of 5 copies, cost per application is a fifth of the real cost per screen, while seconds per application is the real figure. The same "per application" wording means two different things.
   - **Fix:** change only the labels, with no computing:
     - "Decision accuracy (undecided counts as hold)";
     - "Seconds, first start to last finish";
     - "Model cost per application (all copies)";
     - "Seconds per application (worked)" and "Slowest application (worked)".
   - **Test:** assert one label beside its value, because the label strings are untested now (Minor 6).

4. **`dashboard/src/styles.css:434-435`: a missed row is tinted with the hold colour, against `docs/BRAND.md:17, 21`.**
   - **Defect:** the brand gives Amber to hold ("Teal, Amber and Iris ... approve, hold and reject") and Rose to "Highlight or alert". `tr.miss td` uses amber at 16%, and `.badge.hold` (`:170-172`) uses amber at 22%.
   - **Failure scenario:** on a needless hold, the agent's Hold badge sits on a nearly identical amber background and almost disappears. That is the very row the tint is meant to make easy to spot. Every other missed row reads as "hold-ish".
   - **Fix:** a light rose tint (`color-mix(in srgb, var(--rose) 12%, transparent)`), or a rose left border, for `tr.miss`.

5. **`dashboard/src/components/EvaluationPage.tsx:81-90`: polling while an evaluation runs has no test.**
   - **Defect:** every EvaluationPage test serves a `finished` or `stopped` evaluation (`EvaluationPage.test.tsx:13-18, 88-94`). The interval body never runs.
   - **Failure scenario:** deleting the effect, or inverting `running`, leaves every test green. The page then freezes while it is open during a run, and the plan's "polling while running" is unchecked for this page.
   - **Fix:** a fake-timer test like ScoreboardPage's: serve running, then finished. Assert that the rows update, then that the fetch count stops growing.

6. **The tests pin less than their names claim.**
   - **`ScoreboardPage.test.tsx:18-32` ("as the backend sends them"):**
     - The data is already in descending order: 9, then 4.
     - A client re-sort by `number` desc passes, and so does one by `run_id` desc.
     - Following the earlier reviews' line, data that every plausible client sort would reorder pins the order to the backend's. An example is `[number 4, number 9]`, with the expected order 4 then 9.
     - This matters because `startedAfter` reads `list[0]` as the newest.
   - **No test reads a measure's label** (`EvaluationFacts.tsx:10-40`). Every assertion goes by `data-testid`, which is the key. Swapping two labels, such as "Slowest application" and "Seconds per application", leaves every test green.

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?**
  - The backend enforces these rules: N's range (`schemas.py` and `main.py:66-72`), the set (`LabelledSet`), and one run at a time (the service's lock, a 409).
  - It also refuses a sign-off on a copy (`main.py:558, 614`) and computes the misses and measures (`evaluations.py`).
  - The dashboard hides the sign-off form on a copy as presentation only.
  - Nothing deterministic is checked only in the dashboard.
- **For each failure that must not spread, what happens when each call fails? Is there a test?**
  - A refused start shows the backend's message under the form, and `onStarted` doesn't run. Vitest covers 422, 409 and 503.
  - A failed load shows the backend's text (the "No route" tests).
  - An accepted start that never creates a run polls forever with no message (Minor 2). This path has no test.
- **Is any logic, wording, limit or backend path written twice? Is error text matched?**
  - The start-then-poll logic is copied from QueuePage (Minor 1).
  - No limit is repeated, and no error text is matched.
  - Backend paths appear only in `api.ts`. The e2e `api.ts` is test code.
- **Do the agent's tools sit in one module?** This stage doesn't touch them.
- **Are the agent's instructions a goal, inputs and a definition of done?** This stage doesn't touch them.
- **Does anything act on more than it owns?** No. The pages only read and start. `playAgent`'s run id starts a copy inside its own evaluation (`/runs/{run_id}/applications/{id}/start`, `main.py:368`).

**Agent file Check lines that apply:**
- **A test pinning which record a rule picks:** the "newest first" test can't tell the backend's order from a client sort (Minor 6).
- **Metric labels:** see Minor 3.
- **Tests that would fail if their code broke:**
  - The copy sign-off test fails without the guard: yes.
  - The misses test fails if the tint or names came from elsewhere: yes, because the right row is asserted unmarked.
  - The scoreboard polling tests fail without the polling: yes.
  - EvaluationPage polling is untested (Minor 5).
- **Signature change (`playAgent`):** the new argument is optional and last. Existing callers in `e2e/` are unaffected.
- **A new module's names:** `useStart`, `EvaluationFacts`, `formatPercent`, `formatMoney`, `formatOptionalSeconds`, `setLabels` and `missLabels` don't clash with existing names.

## Earlier findings

- **SWARM_4_FIX Minor 1 (the forced and checked test is symmetric):** fixed. `test_evaluations.py:310-311` now uses `("checked","checked")` and `("checked","forced")`.
- **SWARM_4_FIX Minor 2 (an in-progress copy can still be screened alone):** fixed. `submit_screen` refuses a copy whose evaluation isn't running, and `test_a_copy_of_a_stopped_evaluation_gets_no_screen` covers it.
- **SWARM_4_FIX Minor 3 (plan lines name the removed client functions):** fixed. `PLAN_SWARM.md:162` and `:247` name `api.start_run`.
- **SWARM_PLAN, SWARM_1, SWARM_2, SWARM_3, SWARM_3_FIX and SWARM_4:** recorded as fixed in SWARM_4_FIX. This stage touches only SWARM_3's rule-8 fix, which still holds: StartEvaluationForm repeats no limit, and the 422 detail is the backend's string.

## Declined to judge

- **The copy's StatusBadge still reads "Waiting for sign-off" with no form.** The brief asks only that the form go. The label is the backend's status, so renaming it is a product call.
- **The copy page's "Back to the queue" link, and its polling while a stopped evaluation leaves it `waiting`:** both are pre-existing ApplicationPage behaviour that this stage didn't change.
- **The page swaps to the error permanently on a single failed poll** (`setError` is never cleared): this is the same pattern as QueuePage, which the stage didn't introduce.
- **Out-of-order poll responses:** a 2-second interval with no in-flight guard is pre-existing in every page, and I found no reachable harm here.
- **`setLabels` lists the two sets in the dashboard:** these are display names for a choice, not a rule or limit. The backend refuses an unknown set.
- **`GET /evaluations` rescores every evaluation on each poll:** this is backend cost from Phase 4, outside this stage.
- **The browser check was a stub-data Chromium script, not the Playwright MCP server:** the departure is recorded in the plan. I can't run a browser to confirm the light and dark looks.
- **`npm run check`:** I can't run it, so I rely on the caller's figures.

## Process gaps

There are no Critical or Important findings, so no new rule is required. Proposed Check lines for the Minors' classes:
- For Minors 1 and 2: "When a page polls after an action until a new record appears, does the wait end, with a message, if the record never comes? Is the poll-and-wait logic written once and shared across pages?"
- For Minors 3 and 6: "For each figure the dashboard shows, does its label name what the backend's field counts (its denominator, which items, and how an undecided item counts)? Does at least one test assert a label beside its value?"
- For Minor 4: "Does a new highlight reuse a colour that `docs/BRAND.md` gives to a decision or status?"

## Verdict

**Ready to proceed.** Every measure, miss and status on the new pages is the backend's own. The copy's sign-off form is hidden from `copy_of`, there is no limit in the dashboard, and the new tests that exist would fail if their code broke.

Six Minors remain. Fold them into the next commit:
- share the polling logic (rule 10);
- end the wait after a start that never appears, with a message;
- clarify three labels;
- move the miss tint off amber;
- test EvaluationPage's polling;
- make the "newest first" and label tests able to fail.

## What was done

The builder fixed all six Minors, each with a test it saw fail with its fix reverted:

1. `dashboard/src/usePoll.ts` (`usePoll(refresh, active)`) holds the one polling loop for the queue, scoreboard, evaluation and application pages, and `useStartedAfter.ts` the wait after a start for the queue and scoreboard pages.
2. After 30 seconds with no new run, the wait ends: polling stops and the page says "The dispatch (or evaluation) hasn't appeared yet; see the agent's log."
3. The five labels say what the backend counts.
4. A missed row is tinted Rose at 12%, the brand's highlight colour.
5. A fake-timer test of the evaluation page's polling.
6. The order test serves 4 then 9, and a test reads labels beside their values.

Process: the three proposed Check lines are added to `.claude/agents/code-review-agent.md`. The fixes were reviewed again in `docs/reviews/SWARM_5_FIX.md`.
