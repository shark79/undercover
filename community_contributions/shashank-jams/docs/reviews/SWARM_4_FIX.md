# Review: SWARM_4_FIX, the fixes for docs/reviews/SWARM_4.md (Phase 4 of docs/PLAN_SWARM.md)

**Reviewed against:** `docs/reviews/SWARM_4.md`, `docs/PLAN_SWARM.md` Phase 4 and its departures, `docs/SWARM.md` items 5-7, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` "Reviewing", and `docs/STATUS.md`.

**How I reviewed it:**
- I followed the `superpowers:requesting-code-review` reviewer template, which I had loaded for SWARM_4.
- I read the fix hunks of `/private/tmp/claude-501/s/867049544944/scratchpad/phase4_all.diff`, then these files in place:
  - `backend/evaluations.py` in full;
  - `backend/db.py`'s new helpers and `fail_attempt`;
  - the changed parts of `backend/main.py` (`require_belongs`, the start, carry-on and sign-off routes, `run_out`, `evaluation_out`);
  - `agent/screener.py`'s `work`, `carry_on`, `resume_if_paused` and `screen_alone`;
  - `agent/forced.py` and `agent/graph.py`'s step labels;
  - `agent/api.py`;
  - the changed tests in `agent/tests/test_evaluation.py` and `backend/tests/test_evaluations.py`;
  - `scripts/evaluate.py`, `docs/STATUS.md`, `docs/PROCESS.md:26`, and `.claude/agents/code-review-agent.md:51`.

## Strengths

- **The cleanup test can now fail** (`test_evaluation.py:125-144`).
  - It wraps `dispatcher.dispatch` by the importing module's name, so `finished_run`'s global lookup finds the wrapper.
  - The real dispatch screens APP-5014 to a waiting rejection before the raise.
  - It asserts the run is finished, the copy is `waiting_for_sign_off`, and its checkpoint is gone. Removing the `finally` call would fail it.
- **The renames clear every clash.** I applied the new Check line myself. No new top-level name (`cost_by_application`, `work_spans`, `seconds_by_application`, `elapsed`, `score_row`, `screen_routes`, `score_evaluation`, `measures`, `require_belongs`) is defined twice in `backend/`, `agent/` or `scripts/`. No stale call to `row_for`, `evaluations.score` or `experiments.record` remains.
- **Cost and time are computed once.**
  - `run_out` uses the four `db` helpers.
  - `score_evaluation(conn, run)` takes `run.cost`, `run.seconds` and each application's cost from the `Run` it is given.
  - `costs[c["application_id"]]` can't miss, because `copies_of` and `run_out`'s members are both selected by the same `run_id`.
- **One client function per operation.**
  - `api.start_run(kind, at_once, model, effort, labelled)` is called by both runners.
  - Its default `labelled` is client-side only. The backend operation still has no optional input.
  - I found no call left to `start_dispatch_run` or `start_evaluation_run` in code.
- **The "last `submit_screen` step" rule finds the accepted screen.** I checked each case:
  - Steps are ordered by `step_id`, an autoincrement on both engines.
  - A failed attempt's steps all come before the retry's.
  - The graph ends once a screen is accepted (`after_tools` goes to `route`).
  - A carry-on of a screened application releases it, or resumes it at the sign-off, and makes no new submit.
  - A submit always carries a route, since `force_screen` sets `additional_kwargs["submit_screen"]` whenever the reply has a `submit_screen` call.
  - Only copies with a screen are counted (`screened`), so failed and unscreened copies add nothing.
- **`require_belongs` blocks no legitimate path.** I traced each path the coordinator asked about:
  - **A dispatch carrying on a stopped dispatch's application:** it is a queue row in a dispatch run, so it passes.
  - **The service's sign-off resume:** `resume_if_paused` calls `carry_on`, which makes no start or carry-on call, so the check never runs.
  - **A copy's second try in its own evaluation:** `fail_attempt` keeps `run_id` (`db.py:357-369`), so `owns` holds.
  - **Release, park and `fail_screening`:** none of them calls the check.
  - Each of the six new tests would fail without the check. The second run has room, and each start or carry-on would otherwise go through.
- **Fix 7 is done.** `STATUS.md:21-22` give the new 409 text, and `scripts/evaluate.py:4-6` names the seeding as the other reader of `data/evals/`.
- **Both process lines are in place:** `PROCESS.md:26` and the agent file's line 51.

## Critical

None.

## Important

None.

## Minor

1. **`backend/tests/test_evaluations.py:310-311, 323`: the forced and checked test can't tell "last call" from "first call".**
   - **Defect:** c[2] is `("forced", "checked")` and c[3] is `("checked", "forced")`. They mirror each other.
     - The last-call rule gives c2 checked, c3 forced and c4 checked, which is (1, 2).
     - A first-call rule gives c2 forced, c3 checked and c4 checked, which is also (1, 2).
   - **Failure scenario:** `screen_routes` regresses to the first `submit_screen` step on each copy (for example `ORDER BY st.step_id DESC`, or keeping the first match). That counts a refused forced call instead of the accepted checked screen, and the test still passes. That is the exact case the fix was for.
   - **Fix:** break the symmetry, for example c[2] `("checked", "checked")` and c[3] `("checked", "forced")`. Last gives (1, 2); first gives (0, 3).

2. **Minor 6 is only partly fixed: an in-progress copy can still be screened alone.**
   - **Path:** `uv run -m agent E7-APP-5014` on a copy that a stopped evaluation left in progress goes `screen_alone` → `carry_on` → `try_carry_on` (`agent/screener.py:178-205, 289-296`).
   - That path calls no start or carry-on operation, so neither `start_screening`'s refusal nor `require_belongs` runs.
   - The graph runs on the copy's thread under the stopped run's id. `submit_screen` and `release_decision` accept it, and the stopped evaluation's rows, cost and measures change afterwards.
   - The new `PROCESS.md:26` line ("each write operation on those rows refuses that kind itself") covers this.
   - **Fix:** one guard where every path meets, `submit_screen`. It should refuse (409) a copy whose run isn't running. Test it with a copy left in progress by a stopped evaluation, carried on alone, asserting it gets no screen.

3. **Plan lines still name the removed client functions** (`docs/PROCESS.md` "Improving" step 4).
   - `docs/PLAN_SWARM.md:223`, the Phase 4 build line, still says "`start_evaluation_run` making the copies".
   - `PLAN_SWARM.md:162` says "The agent's client has `start_dispatch_run(at_once, model, effort)`".
   - **Fix:** say "`start_run` with kind `evaluation` making the copies" on line 223, and add "(now `api.start_run`, Phase 4)" to line 162.

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?**
  - A copy stays in its evaluation: `require_belongs` (`main.py:325`) on start and carry-on in a run, and `start_screening`'s refusal. The carry-on-alone gap is Minor 2.
  - No sign-off on a copy, and the work lists: unchanged.
  - Forced and checked: `evaluations.screen_routes`.
- **For each failure that must not spread, what happens when each call fails? Is there a test?**
  - Dispatch fails after screens: run finished, waiting thread deleted. The test is now real.
  - The other paths are unchanged from SWARM_4.
- **Is any logic, wording, limit or backend path written twice? Is error text matched?**
  - Cost, spans and elapsed time are each written once in `db`.
  - The 409 copy wording appears in `require_belongs` and in `start_screening`, with the same sentence. That is acceptable, but the shared string could be a constant.
  - The tests match only "copy".
- **Do the agent's tools sit in one module?** Unchanged.
- **Are the agent's instructions a goal, inputs and a definition of done?** Unchanged.
- **Does anything act on more than it owns?** The carry-on into another run, and a copy into a dispatch, are now refused. The remaining gap is Minor 2.

## Agent file Check lines that apply

- **Every other writer of the guarded rows:** start and carry-on in a run, and start alone, all check now. The graph's own writes (`submit_screen`, `calculate_months`, `release_decision`) don't, which is Minor 2.
- **A test of a guard taking its cases from the guard's data:** no. The six tests use literals and real second runs.
- **Metric labels:** `STATUS.md` (the measures line) now says "the screens whose accepted `submit_screen` call, the last on its copy, was forced ... or checked". That matches the code. The test's weakness is Minor 1.
- **Signature changes:** `start_run` replaced two functions. Every caller in `agent/` and the tests was updated. The docs are Minor 3.
- **A new module's names:** clean, as above.

## Earlier findings

- **SWARM_4 Minor 1 (vacuous cleanup test):** fixed.
- **SWARM_4 Minor 2 (rule-10 name clashes):** fixed.
- **SWARM_4 Minor 3 (duplicated cost and time logic):** fixed.
- **SWARM_4 Minor 4 (two client functions for `start_run`):** fixed in code. The plan lines are Minor 3 here.
- **SWARM_4 Minor 5 (forced and checked counted calls):** fixed in code. The test can't fail for the case it targets (Minor 1).
- **SWARM_4 Minor 6 (copy not refused at the write):** partly fixed (Minor 2).
- **SWARM_4 Minor 7 (stale docs):** fixed.
- **SWARM_4 process gaps:** both lines added.
- **SWARM_PLAN, SWARM_1, SWARM_2, SWARM_3 and SWARM_3_FIX findings:** nothing in the fixes touches them. They stand as SWARM_4 recorded.

## Declined to judge

- **`STATUS.md:6` says `db.py` and `evaluations.py` "are the only code that names `data/evals/`":** in context that means the backend, and `scripts/evaluate.py` is stated elsewhere. This wording predates the fixes.
- **The duplicated 409 sentence for a copy** in `start_screening` and `require_belongs`: it is a one-line wording repeat, not logic.
- **`npm run check`:** I can't run it. I rely on the orchestrator's figures: pytest 360 at 98.96%, vitest 59, Playwright 13, exit 0.

## Process gaps

There are no Critical or Important findings, so no new rule is required.
- Minor 2 is the case the new `PROCESS.md:26` line covers. The fix applied it to the operations named in the finding, not to every write on the rows.
- Minor 1's class, a test whose two cases mirror each other so it can't tell two rules apart, has a proposed Check line: "When a test pins which of several records a rule picks (first, last, latest), does its data give a different total under every other plausible pick?"

## Verdict

**Ready to proceed.** All seven SWARM_4 Minors are fixed or mostly fixed, and no fix blocks a legitimate path.
- The last-step rule picks the accepted screen, including after a failed attempt.
- `require_belongs` leaves the sign-off resume, a dispatch's carry-on, a copy's own retry, release, park and fail alone.

Three small Minors remain. Fold them into the next commit before Phase 5:
- break the symmetry in the forced and checked test;
- add the one `submit_screen` guard for a copy whose evaluation isn't running, with its test;
- update the two plan lines.

## What was done

- Minor 1: c[2] is ("checked","checked") and c[3] ("checked","forced"); the builder saw a first-call mutation of `screen_routes` fail the test.
- Minor 2: `submit_screen` refuses (409) a copy whose evaluation isn't `running`, after the idempotent-repeat branch, so a repeat of an accepted screen still answers. Tests: a stopped evaluation's copy gets no screen (backend, and carried on alone through `screen_alone`), both failing before the guard; a copy in a running evaluation is screened and its same screen repeats. The refused attempt still spends its model calls and adds a span and a failed attempt to the stopped evaluation's cost, time and failed count (decision measures unchanged); that is now in `docs/STATUS.md`'s Known limits.
- Minor 3: both plan lines name `api.start_run`.
- Process: the proposed Check line is added to `.claude/agents/code-review-agent.md`.
- This third round was small and test-backed; the orchestrator checked it (`npm run check` with `.env` moved away) rather than running the review agent a third time.
