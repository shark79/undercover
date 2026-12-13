# Code review: harness fix, stage 2

The code review agent's summary, saved word for word. Stage: the agent refactor (fixes for `docs/HUMAN_REVIEW_HARNESS.md` items 1, 2, 3 and 6, and the agent side of 4 and 5), with stage 1's fixes. Reviewed against commit b01838f on 2026-12-12.

## Code review: harness fix, stage 2 (agent refactor plus stage 1's fixes)

**Scope and method.** I read the whole diff and every file it touches. I also read `docs/SPEC.md`, `docs/HARNESS.md`, `docs/TECH_STACK.md`, `docs/STATUS.md` (as it is on disk now), `docs/HUMAN_REVIEW_HARNESS.md`, `docs/reviews/HARNESS_FIX_1.md`, the conftest and the test stubs.
- The plan file you named, `/private/tmp/claude-501/s/867049544944/scratchpad/review-design.md`, does not exist. I reviewed against `docs/HUMAN_REVIEW_HARNESS.md`, `docs/HARNESS.md` and `docs/CODE_STANDARDS.md` instead.
- I skipped `data/`, `labs/` and the three student scripts, as asked. I did not run anything; you report 135 tests passing and clean ruff and pyright.
- The agent bullets in `docs/STATUS.md` on disk do now describe this stage. I checked them against the code (Minor 6).

### Strengths
- **One backend client.** `agent/api.py` is the only client: one function per operation, `Refused` carrying the status and the detail, and a fallback for an error body that is not JSON (`api.py:25-35`). Its tests are `agent/tests/test_api.py`.
- **Refusals become text in one place.** That place is `feedback.py:56-59`. Nothing in `agent/` string-matches `"Refused ("` any more.
- **The tools are clean.** All nine are module-level in `tools.py`, take run state through `context_schema` and `ToolRuntime`, and check no rules. The cap, one-at-a-time and the `left_for_recruiter` checks are in the backend, under `BEGIN IMMEDIATE`.
- **Duplicates are gone.** `missed()`, `put_back()` and the two functions called `work` are gone. `standing()` is shared by the tool reply and the report. `model_name()` is the one default.

### Critical
None.

### Important

**1. When recording an outcome fails while the application is still `in_progress`, the rest of the run is blocked, and the test that claims otherwise passes for the wrong reason.**
- **Where:** `agent/screener.py:120-128`, together with `backend/main.py:264-268`.
- **The defect:** the outcome guard catches the error and returns a line, but the application stays `in_progress` with `run_id` set to this run. From then on, `start_run_screening` refuses every other start in the run: "`<id>` is being screened; screen one application at a time". A retry of the same application is refused the same way.
- **Failure scenario:**
  1. In a run, APP-5001's screener fails (a model timeout).
  2. `api.get_application` (or `api.fail_screening`) then gets a transient 500, for example "database is locked" now that every request takes `BEGIN IMMEDIATE`.
  3. Every later `screen_application` returns "could not start". The nudge fails the same way.
  4. The run ends with "Not screened: …", and only `finish_run` clears APP-5001.
  5. One bad application has effectively stopped the run, which `docs/SPEC.md` (Rules) and HARNESS item 5 forbid.
- **A second trigger:** `screener.py:121-122` records the cosmetic feedback note before the write that matters. If `record_step` fails there, the fail is never attempted. `test_a_backend_error_recording_the_repeated_failure_returns_a_line` hits exactly this case, and the application is left `in_progress`.
- **The test passes for the wrong reason:** `agent/tests/test_run_queue.py`, `test_a_backend_error_recording_one_outcome_is_reported_and_does_not_stop_the_run` (it ends at `:318`), makes `get_application` fail only after the first application was already `decided`. In that state the failure is harmless. Run the same test with a screener that fails, and the second application can no longer start.
- **Fix:**
  - Do the fail first, as one call: a backend operation that fails the attempt only if the application is still in progress, else returns it unchanged. This also puts that check-then-write in one transaction (rule 13).
  - Retry it once on failure.
  - Move the feedback note inside `try_screen`'s guard, for example `stream_screen` records it and re-raises, so its failure only fails the attempt.
  - Add a stub-model test: in a run with a cap of 2, the first screener fails and the outcome call fails once; assert the second application still starts and is decided.

### Minor

1. **`agent/tools.py:119`: there is a real import cycle, hidden by a function-level import.** `tools.py` imports the screener harness, `screener.py` imports `tools`, and the `# noqa: PLC0415` hides it. It works at runtime, but it breaks the split rule 11 asks for ("the tools in one module … the middleware, streaming and reporting elsewhere"). Fix: put the screen function in `QueueContext`, set by `agent/main.py`, which already imports the harness side. That removes both the cycle and the noqa.

2. **`agent/feedback.py:29-30,63`: a call to an unknown tool now gets no help.** The message is "there is no such tool", followed by "A correct call looks like: " with nothing after it. The old message listed the tool names. HARNESS item 10 asks for an example of a correct call, and small models do call tools that don't exist. Fix: pass the agent's tools to `feedback()` and list their names. `test_an_unknown_tool_is_fed_back_too` only checks the prefix, so it can't catch this.

3. **`backend/main.py:475-476`: the backend message hard-codes the limit.** It says "has not failed twice" while `db.MAX_ATTEMPTS` is the limit. The dashboard was changed to read `max_attempts` for exactly this reason, but this message was not. Fix: build the text from `db.MAX_ATTEMPTS`.

4. **`scripts/evaluate.py:86-87` breaks the new rule 9.** It still has its own `httpx.Client` and builds `/api/applications/{i}` itself, against "Nothing else builds a backend path". The code is older than this stage, but the rule is new. Fix: use `api.get_application`.

5. **Rule 10 as worded is broken by the design rule 9 requires.** "Never give two functions the same name" fails for `get_screening_input`, `calculate_score`, `submit_screen`, `release_decision` and `get_candidate_history`. Each exists in `backend/main.py`, `agent/api.py` and `agent/tools.py`, mirroring the operation ids. Fix the rule, not the code: "never give two functions in one module, or two functions that do different jobs, the same name."

6. **Two docs don't match the code.**
   - `docs/STATUS.md:15` says "two guards" and "either way it returns one report line built from the backend's record". In fact there are three guards (start, work, outcome), and the outcome-failure line is not built from the record. Add to Known limits that an outcome that can't be recorded leaves the application in progress until the run finishes or the backend restarts, or fix Important 1 and say what happens instead.
   - `docs/TECH_STACK.md:6` still shows `screen_application(id)`. It is now `(id, run_id, llm)`.

### Review questions
- **Where is each business rule enforced?** In the backend:
  - One at a time and the cap: `main.py:252-277`.
  - The to-do list's cap, unknown ids and `left_for_recruiter`: `main.py:452-482`.
  - K4, the score and the approve bar: `main.py:95-118` and `:319-341`.
  - Release: `main.py:366-381`.

  The tools add none (`tools.py`), and the dashboard reads `max_attempts` (`AttemptPanel.tsx`). One wording copy of the limit is left (Minor 3).
- **What happens when each call on the failure path fails?**
  - Start: `screener.py:110-118`.
  - The work: `:66-76`.
  - The outcome: `:120-128`.
  - The queue: `main.py:60-67`, with `finish_run` failing this run's in-progress application.

  Tests cover each call. The gap: an outcome failure while the application is still in progress, inside a run (Important 1).
- **Is anything written twice?** The waiting filter is once (`api.py:43`), the standing wording once (`tools.py:42`), the model default once (`models.py:19`). Left: "failed twice" (Minor 3).

  **Is error text matched as a string?** Only `scripts/benchmark.py:54-55` counts stored step text by prefix, using the shared constants. That is acceptable.
- **Are the tools in one module, apart from the harness?** Yes: `tools.py`. The harness is in `screener.py` and `main.py`, the middleware in `feedback.py` and `forced.py`. The one caveat is the cycle (Minor 1).
- **Are the instructions a goal, inputs and a definition of done?** Yes, both `queue.md` and `screen.md`. The cap, one at a time and "failed twice" are limits or definitions, which the amended rule 12 allows.
- **Does anything act on more than it owns?**
  - The run no longer touches applications screened alone: `put_back` is gone, and `finish_run` is scoped by `run_id` (`main.py:490`).
  - `db.init` fails everything in progress, as the design accepts.
  - One residual: the outcome step checks status, not ownership (`screener.py:124`). See Declined to judge.

**The areas you asked about:**
- **The guards in `agent/screener.py`:** apart from `BaseException`, nothing escapes `screen_application` (Ctrl-C is meant to pass through to `run_queue`). Escaping is not the remaining problem; leaving the application `in_progress` is.
- **Parallel tool calls in one turn:** handled by the backend under `BEGIN IMMEDIATE` (`main.py:260-277`). `test_two_applications_in_one_model_turn_on_a_cap_of_one_start_only_one` checks it, and it would pass on either the cap guard or the one-at-a-time guard alone. `backend/tests/test_runs.py` tests each of those separately, so the cover is complete.
- **`agent/api.py`'s error handling:** sound. A successful reply whose body is not JSON would raise `ValueError`, not `Refused`. The backend never sends one, so I set it aside.
- **Whether the tests would fail if the code broke:** they would, except the outcome test in Important 1, which passes for the wrong reason.

### Earlier findings (`docs/reviews/HARNESS_FIX_1.md`)
- **Important, the locking gap:** fixed. `db.py:98` takes `BEGIN IMMEDIATE` on every connection, the extra line is gone, and `test_a_start_alone_and_a_start_in_a_run_never_both_win` exists (`test_runs.py:153`).
- **Minor, the repeated `require_status`:** fixed. Only `begin()` has it (`main.py:235`).
- **Minor, the in-progress query written twice:** fixed, with `in_progress_in` (`main.py:221`, used at `:264` and `:490`).
- **Minor, the instructions restating rules:** fixed. Rule 12 is amended, and "Never release a hold" is gone from `screen.md`.
- **Minor, STATUS missing the reseed and the endpoints:** fixed (`STATUS.md:5-7`).
- **Minor, no test for an accepted `left_for_recruiter`:** fixed (`test_runs.py:172`).
- **Stage 2 items it noted:** the agent's copies of the rules and `missed()` are both removed.
- **Process gaps:** fixed. Rule 13 is in `docs/CODE_STANDARDS.md`; the "every other writer" Check line and the inline findings standard are in the agent file.

### Declined to judge
- Screening quality after the instruction rewrites: that needs evals, or the live run capped at five that `HUMAN_REVIEW_HARNESS.md` asks for.
- `db.init` failing another terminal's in-progress application: the design accepts it.
- `db.init`'s `executescript` commits the `BEGIN IMMEDIATE`, so init's check for stuck applications is not under the lock. It runs before the server takes requests, so nothing else is writing.
- A screener still running after a backend restart could fail an attempt another process has since started, because `screener.py:124` checks status, not `run_id` or thread. That needs a restart plus a new start of the same application in that window, so it is unlikely.
- After Ctrl-C, the screener's thread in ToolNode's executor keeps running. This is older than this stage, and the backend refuses its writes.
- An `httpx` error (not a refusal) in `write_todos` or `list_waiting_applications` stops the run. It is not one application failing, and the run still finishes cleanly.
- The missing plan file: reviewed against the human review instead.
- The e2e tests and the dashboard tests: not run (read-only).

### Process gaps
- **Important 1.** The `docs/PROCESS.md` question "what happens when each call on its path fails … Is there a test that makes each one fail?" covers it in principle. A test existed, but it made the call fail in a state where the failure was harmless. New lines:
  - Check line for `.claude/agents/code-review-agent.md`: "For each failure-path test, is the state set up so the failure does harm (still in progress, inside a run, another item after it), and does it assert that the next step still works, not only the returned line?"
  - Addition to rule 4 in `docs/CODE_STANDARDS.md`: "When the failing call is itself the cleanup, catching it is not enough: do the cleanup before any optional write, as one idempotent call, and say what state is left if it still fails."

### Verdict
Not ready to proceed, because of Important 1. The fix is small, in one place: an idempotent fail done first, one retry, the note moved inside `try_screen`'s guard, and one test in a run. The Minor items can ride along with that fix. The rest of the refactor meets `docs/HUMAN_REVIEW_HARNESS.md` items 1, 2, 3 and 6, and the agent side of 4 and 5.

## What was done

- Important 1: `agent/screener.py` settles the attempt first with `fail_if_in_progress` (one atomic call; the backend's 409 means it is no longer in progress, so the record is read) and `settle` tries it twice. The repeated-failure note is recorded inside the work guard (`stream_screen`), so its failure only fails the attempt. New test `test_a_failed_screen_whose_settling_fails_once_does_not_block_the_run`: in a run with a cap of 2, the first screener fails and settling fails once; the second application is decided and the first is retried. It fails with the retry removed. The tests that pinned the old behavior now assert the new one, and the get-application test now fails the read in a state where it matters (a decided screen).
- Minor 1: `QueueContext` carries a `screen` function set by `agent/main.py`; the import cycle and the noqa are gone.
- Minor 2: `feedback(tools, stop_on_repeat)` lists the agent's tool names for an unknown tool, and adds no empty example line. The test asserts the whole message.
- Minor 3: the `update_todos` message is built from `db.MAX_ATTEMPTS`.
- Minor 4: declined. `scripts/evaluate.py` is deliberately outside the product (PLAN.md: the one reader of `data/evals/`, apart from `backend/` and `agent/`), and importing `agent.api` would break the documented `uv run scripts/evaluate.py`. Rule 9 now says its scope is the product.
- Minor 5: rule 10 reworded.
- Minor 6: STATUS describes the three guards and the known limit when settling fails twice; TECH_STACK has the new signatures.
- Process gaps: the Check line in `.claude/agents/code-review-agent.md`, the cleanup sentence in rule 4, and a new PROCESS line: the plan a review checks against lives in `docs/` (this review found the scratchpad plan gone after a restart; it is now `docs/PLAN_HARNESS_FIX.md`).
