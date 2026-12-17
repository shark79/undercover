# Review: SWARM_4, Phase 4 of docs/PLAN_SWARM.md (evaluations)

**Reviewed against:** `docs/PLAN_SWARM.md` (Phase 4, the design sections, the builder's departures and the "Every SELECT on `applications`" table), `docs/SWARM.md` items 5-7 and the Tech team's choices, `docs/SPEC.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` "Reviewing", `docs/TECH_STACK.md`, and `docs/reviews/SWARM_PLAN.md`, `SWARM_1.md`, `SWARM_2.md`, `SWARM_3.md` and `SWARM_3_FIX.md`.

**How I reviewed it:**
- I loaded `superpowers:requesting-code-review` and followed its `code-reviewer.md` template.
- I read the whole diff (`/private/tmp/claude-501/s/867049544944/scratchpad/phase4.diff`).
- Then I read these files in place: `agent/dispatcher.py`, `agent/service.py`, `agent/graph.py` (the step labels), `agent/api.py`, the changed parts of `backend/main.py` (row, start, carry-on, park, release, run_out, run_summary, start_run, the evaluation routes, get_run_work), `backend/db.py` (tables, seed, init, reseed), `backend/evaluations.py`, `scripts/evaluate.py` and the new tests.
- I opened `data/evals/` as the brief allows. The held-out records carry no key field, the held-out candidates are in `data/candidates.json`, and the harder set's ids (APP-52xx) don't clash with the dataset item ids.
- I checked every Langfuse call against the installed 5.2.0 code (`.venv/lib/python3.12/site-packages/langfuse/_client/client.py` and `experiment.py`):
  - `get_dataset` pages through every item, and raises on a missing dataset.
  - `create_dataset_item(..., id=)` upserts. Its docstring says the id is "globally unique and cannot be reused across datasets".
  - `run_experiment(name, run_name, data, task, evaluators, run_evaluators, metadata: Dict[str,str])` is used with the right keywords.
  - The task is called as `task(item=...)`. Item evaluators get `input`, `output`, `expected_output` and `metadata`. Run evaluators get `item_results`.
  - `Evaluation(name=, value=)` is correct.
  - An item evaluator that raises is caught and logged (`client.py:3192-3200`), and so is a run evaluator (`:2934`).
  - Items that come from `dataset.items` carry `dataset_id` and `id`, so the experiment links to the dataset (`:3049-3055`), and `run_name` groups the run.

## Strengths

- **No field of the answer key reaches an application operation, the screener or the dataset.**
  - `answers` is read only in `backend/evaluations.py:51-62` (`copies_of`). `test_only_the_scorer_reads_the_answers_table` pins this.
  - A copy's record comes from `labelled_applications`, which is built from the application files, not the key.
  - The dataset items are `{"application_id": ...}` with no expected output. The task output is the agent's own decision, score, session, cost and time. The metadata is run id, N, set, model and effort.
- **The tiny pick never reads the key** (SWARM_PLAN minor). `tiny` is copied onto `labelled_applications` at seed time (`db.py:357-381`), and `copy_set` filters on `tiny >= :least` (`evaluations.py:19-48`). The test with `answers` emptied would fail if this regressed.
- **The copy filter on the queue is complete.** I grepped every `FROM applications` and `JOIN applications` in `backend/`. They match the plan's table:
  - The two queue readers filter `copy_of IS NULL`: `list_applications` (`main.py:231`) and the dispatch work list (`main.py:874`).
  - Every other read is by id or scoped to a `run_id`.
  - The agent's `list_applications` and `waiting_applications` go through the filtered endpoint.
- **The measures match the brief.** I recomputed the hand-built test:
  - decision accuracy 2/5;
  - accuracy 1/5;
  - cost of mistakes $2,000 + $150 + $40 = $2,190;
  - straight-through 3/5;
  - cost $0.155, or $0.031 each;
  - `seconds` 60, slowest 50, and the per-application average 140/5 = 28.
- **The cost table is right in all nine cases.** `MISTAKE_COST` is keyed by the agent's decision, and a right decision costs 0 whatever it is. Undecided counts as a hold in `decision_accuracy`, `mistake_cost` and `straight_through`. A copy waiting for a sign-off counts as a reject, with no credit.
- **The shared start path can't leak the lock.**
  - `start_in_background` (`service.py:81-93`) takes the lock without blocking, and releases it if the thread fails to start.
  - Both targets release it in a `finally`.
  - `experiments.record` catches everything, and it runs after `finish_run`, so a failed upload can't leave the run unfinished.
  - `forget_waiting_threads` catches each failure, and it runs in `run_evaluation`'s `finally`, after the run is finished.
  - If `start_evaluation_run` fails, it fails before the `try`, so there is no unbound `run` in the `finally`.
- **The scoring is written once.** `scripts/evaluate.py` and `backend/evaluations.py` both use `scoring.check`, `scoring.band` and `scoring.CHECKS`. Treating "no screen" as never accurate matches `evaluate.py`'s "wrong: no screen".

## Critical

None.

## Important

None.

## Minor

1. **`agent/tests/test_evaluation.py:125-147`: the "threads are cleared even when the dispatch fails" test can't fail.**
   - **Defect:** `get_run_work` fails before any copy is screened, so no copy is `waiting_for_sign_off`, and `forget_waiting_threads` has nothing to delete. The test asserts `cleared == []`.
   - **Failure scenario:** move `forget_waiting_threads` out of the `finally` in `dispatcher.py:215-218`, so it runs only on success. The test still passes. The plan's criterion (`PLAN_SWARM.md`, the "its thread is gone" line) cites this test as proof of "the threads are cleared even when the dispatch fails".
   - **Fix:** let the real dispatch screen APP-5014 to a waiting rejection, then raise. For example, wrap `dispatcher.dispatch` to call the original and then raise. Assert that the copy's thread was deleted and the run is finished.
   - Also, `monkeypatch.setattr(dispatcher.api, "get_run_work", ...)` patches `agent.api` itself. That is harmless here, but the replacement `Down` class in the next test is the cleaner pattern.

2. **Rule 10 is broken: functions with different jobs share a name.** Rule 10 says: "Never give two functions in one module, or two functions that do different jobs, the same name".
   - `evaluations.row_for` (`backend/evaluations.py:76`, which scores a copy) and `main.row_for` (`backend/main.py:75`, which returns an application's row or a 404).
   - `evaluations.score` (`:104`, which returns measures and rows) and `scoring.score` (the rubric's weighted score). Both are imported into `main.py`'s namespace as modules, so a reader meets `evaluations.score` next to `scoring.score`.
   - `experiments.record` (`agent/experiments.py:93`, which records a Langfuse experiment) and `graph.record` (`agent/graph.py:107`, which records a message's steps).
   - **Fix:** rename, for example `score_row`, `score_evaluation` and `record_experiment`.

3. **The same logic is written twice (rule 10, "Write each piece of logic once").**
   - `evaluations.seconds_by_application` (`:65-73`) repeats `run_out`'s per-application loop (`main.py:690-693`).
   - The first-start-to-last-finish span in `evaluations.measures` (`:164-168`) repeats `main.py:714-718`.
   - The `SUM(cost) ... GROUP BY application_id` query in `evaluations.score` (`:108-116`) repeats `main.py:675-683`.
   - `evaluation_out` calls `run_out`, which has already computed the run's cost, `seconds` and per-application figures, and then `score` computes them again.
   - **Fix:** have `run_out` use `evaluations.seconds_by_application`, or move that function to `db`, and have `measures` take `run.cost` and `run.seconds` from the `Run` it is given.

4. **Rule 9 is broken, and recorded as a departure: one operation has two client functions.** Rule 9 says "one function per operation". `start_run` now has two client functions, `api.start_dispatch_run` (`agent/api.py:148`) and `api.start_evaluation_run` (`:161`), and neither carries the operation id, which rule 10 asks for ("the agent's api and tool functions share the backend's operation ids on purpose"). The agent file says a recorded breach is still a finding.
   - **Fix:** one `api.start_run(kind, at_once, set, tiny, model, effort)` called by both runners. Otherwise ask the student to accept the pair, and amend rule 9 to say so.

5. **`forced` and `checked` count `submit_screen` calls, not screens.**
   - `evaluations.py:129-139` counts every `tool_call` step whose detail starts with `submit_screen (forced)` or `submit_screen (checked)`. `graph.steps` (`agent/graph.py:95-103`) records one per call, including calls the backend refused and calls in failed attempts.
   - The hand-built test itself gives one copy three steps and expects `checked == 2`.
   - The plan says the measures count "screens forced by the server and only checked by the tool" (`PLAN_SWARM.md:40`), and `Measures` names them as counts. An N=25 arm with more refused submissions would show more "checked" with no more checked screens.
   - **Fix:** count the steps of accepted screens only, or relabel the measures as submit calls in the plan, STATUS and Phase 5's scoreboard. (STATUS already says "steps".)

6. **`backend/main.py:342-346` and `:325-337` (`start_screening` and `begin`): the backend doesn't refuse a copy started alone.**
   - `begin` sets `run_id = NULL`. `copies_of` selects by `a.run_id = :run_id` (`evaluations.py:59`), so the copy drops out of its evaluation's rows, and the totals shrink.
   - **Failure scenario:** a stopped evaluation leaves E7-APP-5014 waiting. Someone runs `uv run -m agent E7-APP-5014` from the copy's page link, and that evaluation's measures change after the fact.
   - Likewise, `start_run_screening` and `carry_on_in_run` don't check that a copy belongs to the run, or that an evaluation run takes only copies. Today only the work lists keep them apart. Rule 8 says "Business rules live in the backend, which refuses what breaks them."
   - **Fix:** refuse (409) `start_screening` on a copy. In `start_run_screening` and `carry_on_in_run`, refuse a copy whose `run_id` isn't this run, and a queue application in an evaluation run. Add a test for each.

7. **Docs stating the old behaviour (`docs/PROCESS.md` "Improving" step 4):**
   - `docs/STATUS.md:21` still says the service "answers 409 'A dispatch is already running' while it is running one". The message is now `service.BUSY`, "A dispatch or an evaluation is already running", and it applies to both starts.
   - `scripts/evaluate.py:4` still says "It is the only code that reads data/evals/". `backend/db.py`'s seeding now reads it too, as rule 9 says.
   - The evaluate command change left no other doc stale. I grepped `docs/`, `labs/`, `scripts/`, `README.md` and `package.json`. The remaining `uv run scripts/evaluate.py` lines are dated results or ticked criteria in `STATUS.md:76,84,94-95`, `PLAN.md`, `PLAN_HARNESS.md`, `PLAN_MONTHS.md` and old reviews. `scripts/benchmark.py`'s `from scripts.evaluate import KEY, check` still resolves.

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?**
  - A copy is never in the queue: `list_applications` (`main.py:231`).
  - A dispatch never works a copy: `get_run_work` (`main.py:874`).
  - An evaluation works only its own copies: `main.py:866`.
  - No sign-off on a copy: `sign_off_rejection` (`main.py:582-587`).
  - One run at a time: `service.running` (`service.py:86`) and `start_run` (`main.py:757`).
  - N from 1 to 25: `StartEvaluation(StartDispatch)` (`schemas.py`).
  - Set and tiny only on an evaluation: the `StartRun` validator.
  - Measures and costs: `scoring.py` and `evaluations.py`; no model writes them.
  - Not enforced at the write: Minor 6.
- **For each failure that must not spread, what happens when each call fails? Is there a test?**
  - Listing the run for cleanup fails: logged, run stays finished. Tested.
  - One thread delete fails: the others are still cleared. Tested.
  - Dispatch fails: run finished, threads cleared. The test is vacuous (Minor 1).
  - Langfuse raises: logged, run finished. Tested.
  - No keys: nothing is recorded. Tested.
  - `run_evaluation` or `record` raises in the service: lock released. Tested.
  - Service down, busy or failing: 503, 409 or 502, with nothing written. Tested.
- **Is any logic, wording, limit or backend path written twice? Is error text matched?**
  - The limit and its message are written once. The 422 handler is narrowed to errors on `at_once`.
  - Duplicated time and cost logic: Minor 3.
  - The tests match only "already running" and "copy" in test assertions. No product code matches error text.
- **Do the agent's tools sit in one module, apart from the harness?** Yes. There is no new tool. `experiments.py` calls only `agent/api.py`.
- **Are the agent's instructions a goal, inputs and a definition of done?** They are unchanged.
- **Does anything act on more than it owns?**
  - `forget_waiting_threads` deletes only the threads of this run's members that are waiting for a sign-off. Those can only be copies, since an evaluation run holds only copies.
  - `stop_running_runs` is called only while the service holds its lock.
  - See Minor 6 for the backend's missing refusals.

## Agent file Check lines that apply

- **Every other writer of the guarded rows:** sign-off refuses a copy. Start, carry-on and park are not copy-aware (Minor 6).
- **Every state a dispatch can meet has a branch:**
  - An evaluation's work list takes `waiting` and `in_progress`. `waiting_for_sign_off`, `decided` and `left_for_recruiter` are left out on purpose.
  - Cleanup branches only on `waiting_for_sign_off`.
- **A table's new columns:** `docs/STATUS.md`'s reseed line covers `copy_of` and the two new tables. SQLite's `drop_all` and Supabase's `DROP SCHEMA` both cover them.
- **Lazily built resources:** `get_client()` is first reached under the busy lock, after the dispatch. `checkpoints.shared()` is still built at startup and before the fan-out.
- **Signature changes:** `run_dispatch` is unchanged. `dispatch_and_log` now takes the body, and only the service calls it. The evaluate command change is covered in Minor 7.
- **"Latest" and list reads:** `GET /api/evaluations` filters `kind = 'evaluation'`, and `evaluation_out` 404s a dispatch. Both are tested.
- **Metric labels:** see Minor 5.
- **Async across loops:** `run_experiment` runs `asyncio.run` in the service thread each time. No async client is built outside it.

## Earlier findings

- **SWARM_PLAN minor on tiny reading the key:** fixed (`db.py:357-381`, `evaluations.py:19-48`). Tested with `answers` emptied.
- **SWARM_PLAN minor on failed, left-in-progress, forced and checked counts:** fixed. `failed_attempts`, `parked`, `forced` and `checked` are in `Measures` and the Langfuse run scores. See Minor 5 for what forced and checked count.
- **SWARM_PLAN findings 1-6:** still fixed. Finding 6 (`get_latest_dispatch`) matters more now that evaluations exist, and it is unchanged.
- **SWARM_1 minors 1-3:** untouched by this stage, still fixed.
- **SWARM_2 Important 1 (the pool built before the fan-out):** still holds (`dispatcher.py:150`, `service.py:34`). `forget_waiting_threads` runs after `dispatch` has built it.
- **SWARM_2 minors 1-5:** still fixed. Minor 2 here is the same class as SWARM_2 Minor 1 (rule 10 names).
- **SWARM_3 Important 1 (the dashboard repeating the limit):** still fixed. The 422 handler was widened to `/api/evaluations` without adding a limit anywhere.
- **SWARM_3 minors 1-3 and SWARM_3_FIX minors 1-2:** still fixed. `test_service.py:142` patches `service.threading` by its own name.

## Declined to judge

- **The service can infer some recruiter decisions from `item_scores`.** `decision_correct = 1` together with the agent's decision gives the recruiter's decision, and `mistake_cost` narrows it. The brief asks for per-item scores in Langfuse, and the plan puts the recording in the service. It is read only after the run finishes, and the screener has no route to it. Whether that is "asking for the decisions" is for the student.
- **Langfuse dataset item ids are project-wide** (`client.py:3639`). APP-50xx and APP-51xx don't clash with the harder set's APP-52xx. I can't see the live project for other datasets.
- **`seconds_per_application` and `slowest` cover only the copies that were worked, while `cost_per_application` divides by every copy:** this is a recorded departure, and the brief's "the average" allows it.
- **`EvaluationRow` has no rationale:** the brief's "records ... rationale" is met by the stored screen. Showing it is Phase 5.
- **The copy page's sign-off form and the Scoreboard:** Phase 5.
- **`experiments.py` as an agent part that rule 11 doesn't list:** the docs sweep is Phase 6.
- **A slow Langfuse holds the busy lock during `record`:** the client's own timeouts bound it, and a dataset fetch that fails raises before `run_experiment`.
- **The threads of a copy's earlier failed attempts stay in storage:** queue applications behave the same way. The brief asks only for the waiting rejection's progress to be cleared.
- **`backend/tests/test_queue.py`'s new test reads files without `encoding="utf-8"`:** this could matter only on Windows with unusual bytes, and I could not show a file that fails.
- **`npm run check`:** I can't run it. I rely on the orchestrator's figures: pytest 354 at 98.95%, vitest 59, Playwright 13, exit 0.

## Process gaps

There are no Critical or Important findings, so no new rule is required. For the classes behind the Minors:

- **Minor 1** is already covered by the Check line "is the state set up so the failure does harm". It was missed at build time.
- **Minors 2 and 3** are already covered by rule 10. Proposed Check line: "When a stage adds a module, grep each of its new top-level function names across `backend/`, `agent/` and `scripts/`: a name already used for another job, or a loop or query that already exists, breaks rule 10."
- **Minor 6.** Proposed line for `docs/PROCESS.md` Planning: "When rows gain a kind that some operations must never touch (a copy, an archived row), each write operation on those rows refuses that kind itself; a filtered read list is not the guard."

## Verdict

**Ready to proceed.**
- The answer key stays out of every application operation, the screener and the Langfuse dataset.
- Every queue reader filters copies.
- The measures match the brief's definitions and the hand-worked figures.
- The shared lock and the cleanup can't leave a run unfinished or the lock held.
- The Langfuse calls match the installed 5.2.0 API.

The seven Minors are small. Fold them into the next commit before Phase 5, especially Minor 1 (make the cleanup-on-failure test able to fail) and Minor 5 (decide what forced and checked count before the scoreboard labels them).

## What was done

The builder fixed all seven Minors, each with a test it saw fail without the fix:

1. The cleanup test lets a real dispatch screen a copy to a waiting rejection, then raises through a wrapped `dispatcher.dispatch`; it asserts the thread is gone and the run finished.
2. Renamed `evaluations.score_row`, `evaluations.score_evaluation` and `experiments.record_experiment`.
3. `backend/db.py` owns `cost_by_application`, `work_spans`, `seconds_by_application` and `elapsed`; `run_out` uses them, and `score_evaluation(conn, run)` reads cost and seconds from the `Run`.
4. One client function, `api.start_run(kind, at_once, model, effort, labelled)`.
5. `forced` and `checked` count screens: for each copy with an accepted screen, whether the last `submit_screen` step on it was forced or checked.
6. `require_belongs`: a copy can't be screened alone, started or carried on outside its evaluation, and a queue application can't enter an evaluation; six tests.
7. STATUS's 409 text and `scripts/evaluate.py`'s docstring.

Process: both proposed lines added (`docs/PROCESS.md` Planning; the agent file's Check). The fixes were reviewed again in `docs/reviews/SWARM_4_FIX.md`.

On "Declined to judge" (the service could infer some recruiter decisions from `item_scores`): the brief asks for per-item scores in Langfuse, so the scores stay; the orchestrator told the student, whose call it is.
