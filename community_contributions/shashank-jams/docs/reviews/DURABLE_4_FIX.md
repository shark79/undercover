# Code review: DURABLE Phase 4 fixes (after DURABLE_4)

I read the fix diff (`/private/tmp/claude-501/s/867049544944/scratchpad/durable_4_fix.diff`) in full, plus `agent/screener.py`, all of `docs/PLAN_DURABLE.md`, `docs/PROCESS.md`, `playwright.config.ts`, the `package.json` scripts, and the step kinds that `e2e/` posts. I ran nothing and did not open `data/evals/`.

## Critical
None.

## Important
None.

## Minor

**1. The "sign-off saved before the pause" test still passes if the `sign_off` node always pauses.** This is DURABLE_4 Minor 3, and it is not fixed in effect (`agent/tests/test_graph.py:823-843`; `agent/graph.py:426-430`).
- **The defect:** suppose `sign_off` ignored the saved sign-off and called `interrupt()` every time. The test would still go green:
  1. `route` reads `waiting_for_sign_off`, and the sign-off lands (`seen` = 1).
  2. `sign_off` pauses.
  3. `run_graph`'s re-read (`screener.py:48-52`) sees the record signed off and `in_progress`. It isn't counted, because it isn't waiting, and it resumes.
  4. `sign_off` reruns, and `release` runs.
- **Why each assertion still holds:**
  - `len(seen) == 1` holds either way.
  - `state_of().interrupts == ()` reads the thread's final state, after the resume. It doesn't show whether the graph ever paused.
  - Decided and one `release` step hold either way.
- **The same gap in the other tests:** none of them can fail on this branch either. `:846-869`, `:1008-1034` and the resume test still pass under that mutation, because the screener's re-read, or a rerun, always resumes.
- **The comment at `:840`, "and didn't pause", isn't proven.** The "What was done" line for Minor 3 makes the same claim.
- **Fix:** record calls to `interrupt` instead of reading the end state. Add `paused = []`, then `monkeypatch.setattr(graph, "interrupt", paused.append)`, then assert `paused == []`. `graph.py` calls `interrupt` through the module's global name, so the patch takes effect. Then check that the test fails with the `if not ...["sign_off"]` guard removed.

**2. The plan's dispatch bullets still disagree with `route`** (`docs/PLAN_DURABLE.md:27-29` against `agent/graph.py:421-424`).
- The plan says "A hold goes to `END`. Anything else goes to `release`."
- The code sends only `in_progress` to `release`. Every other status goes to `END`, and that includes a `decided` application that is already released, for example when `route` reruns after another process released it.
- No result is wrong, because the release is idempotent. But this is a line the build departed from, and the new rule in PROCESS "Implementing" step 4 asks for those to be rewritten.
- **Fix:** "`in_progress` goes to `release`; anything else (a hold, or one already released) goes to `END`." `docs/STATUS.md` already describes the code correctly.

## The e2e flake
Nothing in this phase reaches a Playwright run:
- The backend imports nothing from `agent/` (`backend/main.py:12`).
- `npm run check` runs pytest, vitest and then Playwright one after another (`package.json:15`). Playwright runs with `workers: 1` on its own SQLite file and ports.
- The only backend change e2e can meet is `NewStep.kind` becoming `AgentStepKind`. `e2e/` posts only `read`, `tool_call` and `tool_result` (`harness.spec.ts:41,45`, `sign-off.spec.ts:47,51`), which are all still allowed. A rejected kind would fail every run, not one run in five.
- `screen.md` changed, but no e2e test runs the agent.

So the phase didn't cause the flake. A run taking 44 s against the usual 18 s looks like slow web-server startup or a polling wait running out, but without artifacts I can't say which.

One gap that isn't a defect: `playwright.config.ts` sets no `trace` or `screenshot`, so a failure never keeps anything. Adding `trace: "retain-on-failure"` to `use` would make the next flake diagnosable.

## Earlier findings (DURABLE_4)
- **Important 1 (the plan described the `after_tools` edge):** fixed.
  - Plan lines 22, 26, 102, 137, 252-253 and 274 now describe five nodes, `route` returning `Command(goto=...)`, and `after_tools` as a pure check, with why.
  - "Who carries on what" (line 56) says the next node can't be `route`.
  - The leftover is Minor 2 above.
  - The process gap is fixed: PROCESS "Implementing" step 4 now says to rewrite every plan line the build departed from.
- **Minor 1 (`error` steps could be forged):** fixed.
  - `error` is out of `AgentStepKind` (`schemas.py:1303`), and the comment says why.
  - The test's parameters now include `error`. They are its own list, so the test fails if any of the three kinds is let back in.
  - Nothing in `agent/`, `e2e/` or `scripts/` posts an `error`, `start` or `release` step. `scripts/test_benchmark.py:79` is plain data, not a post.
- **Minor 2 (the second resume wasn't shown to reach the backend):** fixed. `releases == [APP, APP]` proves the fork reran `release`.
- **Minor 3 (the pre-pause sign-off never reached the `sign_off` node):** half fixed. `route` now goes to `sign_off`, but the test still can't tell a skipped pause from a resumed one (Minor 1 above).
- **Minor 4 (the same-turn test couldn't fail):** fixed. `submit_screen` comes first, and your mutation check confirms the test now fails.
- **Minor 5 (the `sign_off` read-failure test was outside a run):** fixed.
  - It runs through `run_two` with a rejection first. The failure is on the second waiting read, which is the `sign_off` node's. It asserts that APP-5002 is screened, that the thread stops with `next == ("sign_off",)` and no interrupt, and that after a sign-off, invoking the thread again leaves it decided.
  - One caveat on the ticked criterion: the test shows the thread being invoked again, while Phase 5's "screened" branch will call `release` directly. Phase 5's criteria already test that path ("`carry_on` on a screened application with no checkpoint releases it with no model call"), so leaving it ticked is acceptable.
- **Minor 6 (Ctrl-C wording):** fixed in the docstring (`screener.py:117-119`), the agent lines in STATUS, and the markdown entry in Known limits.

## Review questions (PROCESS, Reviewing)
Nothing changed since DURABLE_4 except the following.
- **Rules:** still enforced in the backend. The forged-step guard is the schema type (`schemas.py:1303-1309`).
- **Failure paths:** all have tests in a run, now including the `sign_off` read (`test_graph.py:1008-1034`).
- **Written twice:** nothing new.
- **Tools in one module:** unchanged.
- **Instructions:** unchanged.
- **Acting on more than it owns:** unchanged.

## Declined to judge
- **The cause of the single Playwright failure:** no artifacts were kept, and nothing in this phase is on the e2e path.
- **Whether `get_state_history` would also show the earlier pause:** the `interrupt` patch in Minor 1 is simpler and certain, so I didn't trace it.

## Process gaps
None needed, since there are no Critical or Important findings. Minor 1 is the kind of gap the agent file's "Would each test fail if the code it covers broke" line exists to catch. Running a mutation check on each test that names a guard, as you did for Minor 4, would have caught it.

## Verdict
**Ready to tick Phase 4 and commit.**
- Every Important finding is fixed, the process gap is written back, and five of the six Minors are closed.
- The two Minors left are a three-line test change and one plan sentence. They're worth folding in before the commit, and neither blocks it.
- No further review round is needed for these.

## What was done

- Minor 1: the test records calls to `interrupt` and asserts there were none. With the `sign_off` node's guard replaced by `if True:`, the test fails; restored, it passes.
- Minor 2: the plan says `in_progress` goes to `release`, and anything else (a hold, or one already released) to `END`.
- The e2e note: `playwright.config.ts` keeps a trace of any failed test (`trace: "retain-on-failure"`).
