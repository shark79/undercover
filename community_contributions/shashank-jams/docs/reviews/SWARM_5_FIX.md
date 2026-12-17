# Review: SWARM_5_FIX, fixes for the six SWARM_5 Minors

**Stage:**
- The polling is now written once: `usePoll.ts` and `useStartedAfter.ts`, used by the queue, scoreboard, evaluation and application pages.
- After 30 seconds with no new run, the queue and scoreboard pages stop polling and show a message.
- Five measure labels are clearer.
- A missed row is tinted rose instead of amber.
- New tests: polling on the evaluation page, the scoreboard order, labels beside their values, and the give-up on both pages.

**Reviewed against:** `docs/reviews/SWARM_5.md`, `docs/PLAN_SWARM.md` Phase 5, `docs/CODE_STANDARDS.md`, `docs/BRAND.md` and the agent file.

**How:**
- I read in place: `usePoll.ts`, `useStartedAfter.ts`, `ScoreboardPage.tsx`, `QueuePage.tsx`, the polling call in `ApplicationPage.tsx` and in `EvaluationPage.tsx`, `EvaluationFacts.tsx`, `styles.css:434-442`, `ScoreboardPage.test.tsx` and `QueuePage.test.tsx:132-193`.
- I also read `EvaluationPage.test.tsx:101-132`, the `PLAN_SWARM.md` and `STATUS.md` lines that mention the fixes, and the three new Check lines in the agent file.
- `superpowers:requesting-code-review` was already loaded from SWARM_5, and I followed its template.
- I did not open the combined diff file (`phase5_all.diff`). The six fixes live in the files above, which I read in full in the working tree.
- `npm run check` is the caller's result: pytest 363, vitest 81, Playwright 15, exit 0. I can't run it.

## Strengths

- **One polling loop.** Every page now uses `usePoll(refresh, active)` (`usePoll.ts:6-16`). It depends on `[active, refresh]`, and the timer is cleared on unmount and whenever `active` changes.
  - Each `refresh` is a `useCallback`: with `[]` on the queue and scoreboard pages, and `[id]` on the other two. So the interval is never rebuilt on each render.
  - The condition for polling is unchanged on each page:
    - Application page: `waiting` or `in_progress` (`ApplicationPage.tsx:55`).
    - Evaluation page: `running` (`EvaluationPage.tsx:80`).
    - Queue page: no dispatch, a running one, or a start pending (`QueuePage.tsx:40-43`).
    - Scoreboard: any evaluation running, or a start pending (`ScoreboardPage.tsx:29-32`).
- **`useStartedAfter` works out "waiting" from data, not from a flag it clears.**
  - `waiting` is `after !== undefined && latestId !== undefined && latestId === after.id` (`useStartedAfter.ts:12-13`). As soon as a newer run id arrives, pending ends, exactly as before.
  - The give-up timer is cleared when the run appears, and on unmount (`:15-23`).
  - The stale closure is in the safe direction, as in the old code. `markStarted` runs from the click-time render's `onStarted`, so it records the id that was newest before the start. If a poll brings in the new run before the POST answers, `waiting` is false at once. That case is reachable on the queue page, which polls while there is no dispatch.
- **Starting again after a give-up works, judging from the code.**
  - `markStarted` sets `gaveUp` to false and gives `after` a new object (`:28-31`).
  - `after` is in the effect's dependencies, so a new 30-second timer starts even though `waiting` stays true.
  - A refused re-start never calls `markStarted`, so the earlier message stays.
- **Rule 8 holds.**
  - `GIVE_UP_MS = 15 * POLL_MS` is how long the page waits for a record to show up. It is not a business rule or limit: nothing in the backend owns it, and the backend refuses nothing on that basis.
  - The message names no backend rule.
  - Each measure label now says what the backend computes (`EvaluationFacts.tsx:14, 27, 32, 37, 42`), and the values are still only formatted.
- **Every new or changed test can fail.**
  - The order test serves 4, then 9 (`ScoreboardPage.test.tsx:18-32`). A client-side newest-first sort would give 9, 4 and fail it.
  - The label test reads each `dt`'s next sibling `dd` (`:62-65`), so swapping the two time labels fails it.
  - The evaluation page polling test (`EvaluationPage.test.tsx:101-132`) fails if the polling is removed (status stays Running, agent stays "No decision"). It also fails if the polling doesn't stop (the call count keeps growing).
  - The give-up tests (`ScoreboardPage.test.tsx:157-183`, `QueuePage.test.tsx:166-193`) assert three things: no alert at 20 seconds, the alert at 31, and no more fetches over the next 10. That pins the give-up from both sides, so a timer that is too short, missing, or doesn't stop polling all fail.
- **The miss tint is Rose at 12%** (`styles.css:434-436`), which is the brand's highlight colour. It no longer clashes with the amber Hold badge.
- **The docs agree with the code.**
  - `PLAN_SWARM.md:296` gives the 30-second bound, and `:298` the rose tint.
  - `STATUS.md:30-31` give both pages' messages.
  - The three proposed Check lines are in the agent file (`:51-53`).

## Critical

None.

## Important

None.

## Minor

1. **`dashboard/src/useStartedAfter.ts:23`: starting again after a give-up has no test, and it depends on `after` being in the effect's dependencies.**
   - **Defect:** on a second start where the newest run is unchanged, `waiting` stays true. Only the new `after` object restarts the give-up timer.
   - **Failure scenario:**
     - Someone trims the dependencies to `[waiting]`, which looks harmless, and every test stays green.
     - A recruiter's first start never appears, and the page gives up.
     - They start again. The service accepts, but again creates nothing.
     - `gaveUp` is reset to false, `pending` becomes true, and no timer ever sets it back. The page polls every 2 seconds until it is closed, which is the SWARM_5 Minor 2 bug coming back through the re-start path.
   - **Fix:** extend one give-up test so the stub accepts a second start after the alert, then advance 31 seconds and assert the alert again and that the fetches stop. One page is enough, since both use the hook.

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?**
  - Unchanged: in the backend.
  - The 30-second wait is page timing, not a rule (see Strengths).
- **For each failure that must not spread, what happens when each call fails? Is there a test?**
  - When a start is accepted but no run appears, the page gives up after 30 seconds with a message and stops polling. Both pages have a test.
  - Starting again after that has no test (Minor 1).
- **Is any logic, wording, limit or backend path written twice? Is error text matched?**
  - The polling and the wait after a start are each written once now.
  - The two messages differ only in the word "dispatch" or "evaluation". That is wording, not logic.
  - No error text is matched.
- **Do the agent's tools sit in one module?** Not touched.
- **Are the agent's instructions a goal, inputs and a definition of done?** Not touched.
- **Does anything act on more than it owns?** No.

**Agent file Check lines that apply:**
- **Polling after an action:** the wait ends with a message after 30 seconds, and the logic is shared. Starting again is Minor 1.
- **Labels:** each label names what is counted, and a test asserts two labels beside their values.
- **Brand colour:** Rose for the miss highlight, no longer the hold colour.
- **A test pinning which record a rule picks:** the order data now tells a client sort apart from the backend's order.

## Earlier findings

- **SWARM_5 Minor 1 (the polling logic copied into each page, rule 10):** fixed. Each page now uses `usePoll`, and the queue and scoreboard pages use `useStartedAfter`.
- **SWARM_5 Minor 2 (endless, silent polling after a start that never appears):** fixed, with tests on both pages. Starting again after a give-up is untested (Minor 1).
- **SWARM_5 Minor 3 (labels):** fixed. All five labels changed as proposed.
- **SWARM_5 Minor 4 (the miss tint in amber, the hold colour):** fixed. It is Rose at 12%.
- **SWARM_5 Minor 5 (no test of the evaluation page's polling):** fixed. The new test fails if the polling is removed or never stops.
- **SWARM_5 Minor 6 (tests that could not fail):** fixed. The order test and the label test both can now.
- **Earlier reviews:** unchanged, as SWARM_5 recorded.

## Declined to judge

- **After a give-up, a run that appears later isn't shown until the page reloads.** The polling has stopped and the message points to the agent's log, so I took that as the intended trade-off.
- **After a reseed with the page open, the message can come back.** If the start was made from an empty list (`after.id` null), and `npm run seed` then empties the runs, `waiting` becomes true again and the message appears 30 seconds later. Reseeding requires stopping `npm run dev`, so this is out of the normal workflow.
- **The bound is wall-clock time (`setTimeout`), not 15 counted polls.** The two are the same in practice, and the docs say 30 seconds.
- **`npm run check`:** I rely on the caller's figures.

## Process gaps

There are no Critical or Important findings, so no new rule is required. For Minor 1's class, I propose this Check line: "When a hook's timer or effect must restart on a repeated action with the same derived state, does a test repeat the action and assert that the timer fires again?"

## Verdict

**Ready to proceed.** All six SWARM_5 Minors are fixed. The shared hooks change no page's polling, apart from the intended give-up. The 30-second bound is page timing, not a backend rule. Every new test would fail if its code broke. One small Minor remains: add a test for starting again after a give-up, and fold it into the next commit.

## What was done

- Minor 1: the scoreboard's give-up test now starts again after the alert, advances 31 seconds, and asserts the alert again and that the fetches stop. With the effect's dependencies trimmed to `[waiting]` it fails (checked), and it passes as built.
- Process: the proposed Check line is added to `.claude/agents/code-review-agent.md`.
