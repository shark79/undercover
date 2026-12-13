# Code review: harness fix, fixes for the stage 2 review

The code review agent's summary, saved word for word. Stage: the fixes for `docs/reviews/HARNESS_FIX_2.md`. Reviewed against commit b01838f plus the working tree on 2026-12-12.

## Code review: harness fix, fixes for the stage 2 review

**Scope and method.** I read the whole diff and every file it touches, in full: `agent/screener.py`, `agent/feedback.py`, `agent/main.py`, `agent/tools.py`, `agent/api.py`, `backend/main.py` (start, fail, steps, screen, todos), `backend/db.py` (`connection`, `fail_attempt`, `init`), `backend/schemas.py` (`FailScreening`), `agent/tests/test_run_queue.py`, `agent/tests/test_screener.py`, the conftest and the docs. I reviewed against `docs/reviews/HARNESS_FIX_2.md`, `docs/PLAN_HARNESS_FIX.md`, `docs/HUMAN_REVIEW_HARNESS.md` and `docs/CODE_STANDARDS.md`. I ran nothing: you report `npm run check` green, with 136 pytest tests. I did not open `data/evals/`. The superpowers skill says to dispatch a subagent. I did not, because the agent file forbids it, and I followed its `code-reviewer.md` template myself.

### Strengths
- **Important 1 is fixed at the root.**
  - The cleanup is now one atomic backend call. `fail_screening` checks `in_progress` and writes in one `BEGIN IMMEDIATE` transaction (`backend/main.py:283-286`).
  - It runs first, and `settle` tries it twice (`screener.py:85-104`).
  - A lost reply is safe. If the first fail committed but the client saw an error, the retry gets 409 and reads the record, so there is no double fail.
- **The optional note can no longer skip the cleanup.** The repeated-failure note is now recorded inside the work guard (`screener.py:69-73`).
- **The 409 handling uses the status code.** `refusal.status != NOT_IN_PROGRESS` (`screener.py:93-95`), and 409 is the only refusal `fail_screening` can raise, through `require_status`. A 404 or 500 is re-raised and retried. A failing `get_application` after a 409 also comes out of `fail_if_in_progress`, so it is retried too.
- **The new run test sets up a harmful state.** It runs in a run with a cap of 2, the first screener fails, and settling fails once. It then asserts that the next step works (the second application is decided) and that the first is retried. You confirmed it fails without the retry.
- **The import cycle is gone.**
  - `tools.py` imports only `agent.api` and `backend.schemas`.
  - `screener` → `tools` and `feedback` → `tools`, with nothing going back.
  - The screen function is injected through `QueueContext` (`main.py:30-32`), so the tool stays module-level and the `noqa` is gone.
- **The unknown-tool feedback is fixed.**
  - It lists the agent's own tool names (`feedback.py:31-32,50`) and drops the empty example line (`:68-69`).
  - The test asserts the whole message (`test_screener.py:278-285`).
  - The queue agent gets `QUEUE_TOOLS`, whose `screen_application` name matches the tool's registered name.
- **The limit wording comes from the backend.** The `update_todos` message is built from `db.MAX_ATTEMPTS` (`backend/main.py:475`), and both tests are updated.

### Critical
None.

### Important
None.

### Minor

1. **`agent/screener.py:93-95`, with `agent/tests/test_run_queue.py:328-331`: the status check that makes Important 1's fix work in production has no test.**
   - **Why the tests miss it:** the conftest uses `TestClient(app)` with its default `raise_server_exceptions=True`. In tests, a server error therefore reaches `api.call` as a raw exception. In production, a locked database is an unhandled `sqlite3.OperationalError`, FastAPI answers 500, and `api.call` raises `api.Refused(500, "Internal Server Error")`.
   - **What the tests stub:** the new test and `test_a_backend_error_failing_the_application_is_tried_twice_then_reported` both stub `fail_screening` with a `RuntimeError`, which bypasses the `except api.Refused` branch.
   - **Failure scenario:** someone simplifies lines 93-96 to "on any refusal, read the record". Every test still passes. In production, a 500 on the fail then reads an `in_progress` record and reports "back in the queue (attempt 0 of 2)". The application stays in progress, and the run is blocked: Important 1 is back.
   - **Fix:** in the new test's `flaky`, raise `api.Refused(500, "database is locked")` instead of `RuntimeError`. That one test then covers both the retry and the status check.

2. **`docs/CODE_STANDARDS.md:6,11`: two rules, as worded, don't match the code they describe.**
   - **Rule 4** says "do the cleanup before any optional write". `stream_screen` records the repeated-failure note before `settle` runs (`screener.py:69-73`). The intent is met, because the note's failure only fails the attempt and cannot skip the cleanup, but the wording is not. Suggested wording: "do the cleanup as one idempotent call that no optional write can skip".
   - **Rule 9** says the offline tools in `scripts/` "keep their own client". `scripts/benchmark.py:28-30` imports `agent.api` and `agent.screener`. Only `scripts/evaluate.py` keeps its own client. Suggested wording: "may keep their own client".

### Review questions
- **Where is each business rule enforced?** In the backend:
  - The in-progress check on a fail: `backend/main.py:284`, inside the locked transaction.
  - The limit in the `left_for_recruiter` message: `main.py:475`, from `db.MAX_ATTEMPTS`.

  No tool adds a rule, and `settle` is harness, not a tool.
- **What happens when each call on the failure path fails?**
  - Start: `screener.py:140-148`. Tests at `test_screener.py:270`, `:372` and `:383`.
  - Work, including the note: `:65-82`. Tests at `:241`, `:335` and `:358`.
  - Settling: `:99-104`. Tests at `test_screener.py:303` and `test_run_queue.py:321`.
  - The read after a 409: `:96`. Tests at `test_screener.py:321` and `test_run_queue.py:295`.
  - The report: `:150-153`.
  - The queue: `main.py:63-70`, with `finish_run`. Tests at `test_run_queue.py:348` and `:363`.

  The gap is the Refused(500) branch (Minor 1).
- **Is anything written twice? Is error text matched as a string?**
  - Nothing new is written twice, and the limit text now comes from `MAX_ATTEMPTS`. STATUS prose saying "failed twice" is description, not a copy of the limit.
  - No error text is matched: the 409 check is a status code from `Refused.status`.
- **Do the tools sit in one module, apart from the harness?** Yes, `tools.py`, and there is no cycle now. `QueueContext.screen` is a callable set by the harness. That is run state through `context_schema`, not a tool built as a closure.
- **Are the instructions a goal, inputs and a definition of done?** This diff doesn't touch them.
- **Does anything act on more than it owns?** `fail_if_in_progress` checks status, not ownership. See Declined to judge.

**Your focus questions:**
- **Is Important 1 truly fixed?** Yes.
- **Can anything else leave an application in progress inside a run?** I found no other path in code apart from settling failing twice.
  - Every `Exception` from the work is caught (`try_screen`).
  - A `report()` error happens after settling.
  - A `BaseException` (Ctrl-C) goes to `run_queue`, whose `finish_run` fails the run's in-progress application.
  - Parallel starts are refused under the lock.
  - The one remaining theoretical path is an ambiguous start: the server commits, but the client sees an error. See Declined to judge.
- **Is the 409 handling correct?** Yes.
- **Are the import cycle and the feedback example fixed?** Both are fixed.
- **Do the docs match the code?** Yes:
  - `STATUS.md:15` describes three guards and settling first, tried twice.
  - `STATUS.md:84` gives the known limit.
  - `TECH_STACK.md:5-6` gives `run_queue(cap, llm, screener_llm)` and `screen_application(id, run_id, llm)`, which match the code.
  - The `screen_application` docstring matches.
- **Is declining Minor 4 sound?** Yes.
  - `PLAN.md:13` makes `scripts/evaluate.py` the one reader of `data/evals/`, apart from `agent/`.
  - The documented command `uv run scripts/evaluate.py` runs it as a script, so `agent.api` would not import without changing that command.
  - Rule 9 is now scoped to the product. Its "keep their own client" wording is Minor 2.

### Earlier findings
- **`HARNESS_FIX_2.md`:**
  - Important 1: fixed, as above. The test gap is Minor 1.
  - Minor 1, the import cycle: fixed.
  - Minor 2, the unknown-tool feedback: fixed.
  - Minor 3, the hard-coded limit: fixed.
  - Minor 4, `scripts/evaluate.py`'s own client: declined, and the reason is sound.
  - Minor 5, rule 10's wording: fixed.
  - Minor 6, the docs: fixed. STATUS and TECH_STACK are updated.
- **`HARNESS_FIX_1.md`:** these areas are untouched by this diff, and the findings are still fixed.
  - `BEGIN IMMEDIATE` is at `db.py:98`.
  - `require_status` is only in `begin` (`main.py:235`) and the per-endpoint checks.
  - `in_progress_in` is at `main.py:221` and used at `:264`.
  - The rule 12 changes and the STATUS entries for the reseed and endpoints are in place.
  - The `left_for_recruiter` test exists.
- **Process gaps from stage 2, all applied:**
  - The Check line in `.claude/agents/code-review-agent.md:37`.
  - The cleanup sentence in rule 4 (`CODE_STANDARDS.md:6`).
  - The `PROCESS.md:45` line saying the plan lives in `docs/`.
  - The plan is now `docs/PLAN_HARNESS_FIX.md`.

### Declined to judge
- **An ambiguous start.** If `start_run_screening` commits but the client raises a non-Refused error, the code returns "could not start" and leaves the application in progress in the run. This needs a server stall longer than httpx's 30 s timeout, while sqlite's default busy timeout of 5 s fails first with a rollback, or a crash, which the restart's `db.init` cleans up. Unlikely.
- **The retry can act on more than it owns.** If the first fail commits and its reply is lost, and another terminal starts the same application alone before the retry, the retry fails that other attempt. This is the same status-not-ownership item the stage 2 review declined. Passing `thread_id` to `fail_screening` would close it.
- **A lost reason.** When the repeated-failure note itself fails to record, the attempt's error says "The run failed: The backend went away", and the repeated-failure reason is lost. This is cosmetic: the steps before it are recorded.
- **The known limit, worded for a run.** For a screen alone with no run, only a backend restart clears it. The wording "or the backend restarts" covers that.
- **The queue agent's unknown-tool message has no test of its own.** It goes through the same code as the screener's, which is tested.
- **Running the checks.** I am read-only, so I relied on the results you reported.

### Process gaps
There are no Critical or Important findings, so none are required. For the class behind Minor 1, here is an optional Check line for `.claude/agents/code-review-agent.md`:
- "For each test that makes a backend call fail, does it fail the way production does (`api.Refused(<status>, ...)` from `api.call`, since the TestClient raises server errors instead of returning 500), so every branch on a status code is exercised?"

### Verdict
Ready to proceed. Important 1 is fixed: the cleanup is one atomic, idempotent call, made first and retried, and a test proves the run goes on in the harmful state. Every Minor is fixed, and the declined one has a sound reason. Two small Minors are left. Minor 1 is a one-line test change that pins the status check against production's Refused(500). Minor 2 is a wording fix to rules 4 and 9. Both can go with the next commit.

## What was done

- Minor 1: the new test's `flaky` raises `api.Refused(500, "database is locked")`. With the status check removed, the test fails; restored, it passes.
- Minor 2: rule 4 now says "do the cleanup as one idempotent call that no optional write can skip"; rule 9 says the offline tools "may keep their own client".
- Process gap (optional): the Check line is added to `.claude/agents/code-review-agent.md`.
- Declined to judge, passing `thread_id` to `fail_screening` to close the status-not-ownership item: left for a later build; it needs a backend change and the window is a lost reply plus a start from another terminal.
