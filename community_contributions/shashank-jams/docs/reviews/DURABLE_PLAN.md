# Plan review: DURABLE (PLAN_DURABLE.md against DURABLE.md), before any code

This is a review of the design, read against the current code. It uses `docs/SPEC.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md`, `docs/TECH_STACK.md`, `docs/STATUS.md`, `docs/HUMAN_REVIEW_HARNESS.md`, the course lab `labs/week2day3.ipynb`, and the installed sources in `.venv/lib/python3.12/site-packages/`: langgraph 1.2.24, langgraph-checkpoint 4.3.2, langgraph-checkpoint-postgres 3.2.1, psycopg 3.3.9, psycopg_pool 3.3.3, langfuse 5.2.0 and langchain-core 1.8.5. SQLAlchemy is not installed.

**What the plan gets right.** Tracing comes first. Releasing has a node of its own, so nothing writes before `interrupt()`. The `sign_off` node checks the backend before it pauses. The backend owns the routing and the release rule. Submitting a screen and releasing are made idempotent in the backend, not in the graph. The design is in the lab's style.

## Critical

None.

## Important

**1. A screened application left `in_progress` blocks the rest of its run.**
- Where: plan lines 33-41 (the statuses), 83-86 (the failure paths) and 139-150 (Phase 3); `backend/main.py:251-258` and `:294-298`.
- The defect: `start_run_screening` refuses every new application while any application in the run is `in_progress` (`in_progress_in`). The plan adds three ways for a screened application to sit in `in_progress` inside a live run:
  - a signed-off rejection whose resume fails or never arrives: the service is down, or `carry_on` errors and "stays in_progress for the next run";
  - an approve whose release fails;
  - an approve whose checkpoint `put`, or whose post-submit `get_application` in the `tools` node, fails after `submit_screen` committed.

  In each case `fail_screening` is refused because the application has a screen, so `settle` leaves it `in_progress`.
- Failure scenario: a run with `--cap 5`. APP-2 is rejected and waits for a sign-off. During APP-3 a recruiter signs off while the agent service is not running. APP-2 is now `in_progress` with `run_id` set to this run. APP-4 and APP-5 come back as "could not start: APP-2 is being screened". This breaks SPEC's "One bad application never stops the run" (the same class as HUMAN_REVIEW_HARNESS #1). It also makes the plan's claims at lines 84 and 86, that "the run goes on", false once a screen is accepted.
- Fix: the busy check counts only in-progress applications with no screen (`... AND application_id NOT IN (SELECT application_id FROM screens)`). A screened application needs no model and no run slot to be released. Add a test inside a run with a second application after it, for a failed release and for a sign-off with no service, asserting the second application starts.

**2. `carry_on`'s dispatch table contradicts its own success criteria, and runs threads another process is still running.**
- Where: plan lines 218-225, 234 and 239.
- (a) Its "checkpoint with a next node: invokes with `None`" branch is what the service runs on every sign-off. A recruiter can sign off as soon as `submit_screen` commits `waiting_for_sign_off`. Up to the moment the live graph's interrupt is saved, its latest checkpoint has a next node (`tools`, then `sign_off`) and no interrupt. So the service re-runs `tools` and `sign_off`, then releases, on a thread the CLI is still running. Two processes write checkpoints to one thread. The Phase 5 test at line 234 ("changes nothing, and that graph releases on its own") cannot pass against this table, and the Known limit at line 251 ("waits for the next run") contradicts it too.
- (b) There is no branch for an application that is waiting, decided or left for a recruiter. "No checkpoint yet: starts the graph" would call the model on the curl to a waiting APP-5001 at line 239, which the criterion says "changes nothing". Any stray POST to the service would spend money.
- (c) "No checkpoint yet" on an application that already has a screen would screen it again. That can happen with an `InMemorySaver` that is not one per process, or with lost checkpoints. The new screen differs, so it is refused (409). The application can't be failed, so it stays `in_progress` for good, and every later run repeats the model calls.
- Fix:
  - The service resumes only a thread paused at an interrupt, with a sign-off saved.
  - `carry_on` leaves anything that isn't `in_progress`.
  - A screened application with no pending node goes straight to the release path and never to the model.
  - The `InMemorySaver` is one per process.
  - To close the window, the screener reads the application once more after the graph pauses, and resumes in-process if the sign-off has landed.

**3. Decision 1's safety claim is incomplete, and the plan reverses an earlier human-review fix without saying so.**
- Where: plan lines 62 and 226; `backend/main.py:349-362`; `agent/tests/test_run_queue.py:289-298`; `docs/STATUS.md:14`; `docs/HUMAN_REVIEW_HARNESS.md:11`.
- The defect: approves now stay `in_progress` after their screen until released, and `calculate_months` only checks `in_progress`. When two processes work one application, which the plan accepts, the second process's recount is accepted and overwrites the count behind the stored screen. The second screen is refused, but the count is not, so "the backend still stops anything happening twice" is not true. The dashboard then shows months that don't match the stored K1 and K2.
- Starting a run now carries on every in-progress application, including one being screened alone in another terminal and one the agent service is resuming. That is HUMAN_REVIEW_HARNESS #5 in a new form, and it reverses the existing test and the STATUS line "It never touches an application screened alone in another terminal". The plan lists neither.
- Fix:
  - `calculate_months` refuses a different count on a screened application with 409, and returns the stored count for the same roles, the same pattern as `submit_screen`.
  - Decision 1 names the test and the doc lines it deliberately reverses, so the student decides knowingly.
  - Alternative: scope a run's carry-on to the unfinished run's applications and to paused sign-offs, and leave stopped solo screens to `uv run -m agent <id>`, which the plan already supports.

**4. Tests will call the dev agent service.**
- Where: plan lines 102, 113 and 142; `conftest.py`; `backend/tests/test_screening.py:64,120`.
- The defect: `RESUMESCREENER_AGENT` defaults to `http://127.0.0.1:8102`, the service `npm run dev` starts. The planned autouse fixture removes only `DATABASE_URL` and the Langfuse keys. The TestClient runs a background task before it returns, so every existing sign-off test POSTs to 8102.
- Failure scenario: the pre-commit hook runs pytest while `npm run dev` is up. The dev service gets "resume APP-5001" and calls `carry_on` against the real records on Supabase. If APP-5001 is in progress there, it carries the work on with paid model calls.
- Fix: the same autouse fixture points `RESUMESCREENER_AGENT` at a stub or a closed port. Only the one test that checks the call stubs `backend/agent_service.py`.

**5. "Builds the engine once" breaks the per-test and per-benchmark databases.**
- Where: plan lines 113-114; `conftest.py:11`; `scripts/benchmark.py:94-95`; `scripts/test_benchmark.py:19`.
- The defect: each test sets `RESUMESCREENER_DB` and then starts the app, and the benchmark sets it after importing `backend.main`. If `settings.py` reads the environment at import, or the engine is cached, the tests share one database: the first test's, or `backend/resumescreener.db`. "The queue lists 25 waiting" then fails, and the benchmark writes into the dev SQLite file.
- Fix: `db.init()` builds the engine from the settings as they are when it runs, or the engine is cached by URL. Say so in the plan.

**6. The benchmark would run on Supabase.**
- Where: plan lines 99-101; `scripts/benchmark.py:3-5,93-96`.
- The defect: the plan has `scripts/benchmark.py` load `.env`, and `.env` now holds `DATABASE_URL`. Its in-process backend then uses Supabase and its screener uses the Postgres checkpointer. That breaks the docstring's "its own fresh database", and the benchmark screens and releases the real queue (or is refused on it, since the database is never reset).
- Fix: after loading `.env`, the benchmark removes `DATABASE_URL`, or loads only the model keys. Add a test that the benchmark's engine is SQLite with `DATABASE_URL` set.

**7. Several failure-path tests would pass without proving anything, and some calls on the path have none.**
- Where: plan lines 84, 86 and 204-205.
- The defect: "a checkpointer whose `put` raises" fails at the input checkpoint, before any node runs, so it never tests a failure after a screen was accepted, which is the harmful one (see #1). The failed-release test is not run inside a run with another application after it. Three calls on the new nodes have no failing test: the `sign_off` node's backend read, the `tools` node's post-submit `get_application`, and the release node's `record_step` after the release commits.
- Fix: make `put` raise on the N-th call, after `submit_screen`. Run the release and checkpoint tests inside a run with a second application, and assert the second one starts. Add one test each for the three reads and writes above (`PROCESS.md` Planning, the third bullet).

## Minor

1. **The step limit isn't per application.** `recursion_limit` counts per invoke (`langgraph/pregel/_loop.py:1923`: `self.stop = self.step + recursion_limit + 1`), so each carry-on after a kill gets a fresh 60. Plan line 187 says "stays 60 for each invoke". Accept and document it, or keep the count in the state.
2. **Ctrl-C in a queue run doesn't stop the screen partway.** The screener runs inside the queue agent's ToolNode on a worker thread (`langgraph/prebuilt/tool_node.py:843-845`). Ctrl-C lands in the main thread, and the executor's shutdown waits for the screen to finish. The planned test at line 235 raises `KeyboardInterrupt` inside the worker, which a real Ctrl-C never does. Write in Known limits that Ctrl-C finishes the current application. The `kill -9` live check is the real test of a stop partway.
3. **There is no `release` step kind.** The release node "records a `release` step" (line 181), but `StepKind` (`backend/schemas.py:202`) and `dashboard/src/types.ts:94` have no `release`. As planned, every release would be followed by a 422 that fails the screen. Add the kind, or record the release as an existing kind.
4. **The carry-on must come before the early return.** `run_queue` returns `NOTHING_WAITING` before starting a run (`agent/main.py:58-60`). With nothing waiting, stopped applications and the unfinished run would never be dealt with. Carry on first, then count what is waiting.
5. **The feedback logic would be written twice.** The error-plus-example text and the "same failure twice" check live inside `feedback()`'s closure (`agent/feedback.py:53-75`), not in reusable helpers. Extract one helper for the `tools` node, and drop `stop_on_repeat`: once the screener leaves, its only remaining caller passes `False` (rule 10).
6. **The plan doesn't say how the tools get their runtime.** The tools take `runtime: ToolRuntime[ScreenerContext]`, and a hand-written `tools` node has to build that. LangGraph's `context` is "the static context to use for the run" (`pregel/main.py:2790`) and is not checkpointed, so every resume would have to pass it again. Build `ScreenerContext` from `state["application_id"]`, or use the lab's `ToolNode`, which injects the runtime and takes `wrap_tool_call` (`tool_node.py:777`).
7. **`carry_on` has no way to take a stub model.** `models.model()` reads `os.environ["OPENROUTER_API_KEY"]` (`agent/models.py:36`). With `.env` moved away, a `carry_on` that builds the graph's model raises `KeyError`, its guard returns a line, and the resume tests fail. Give `carry_on` an `llm` parameter, as `run_queue` has, or build the model only when the `agent` node runs.
8. **`runs.number` won't autoincrement on SQLite.** The plan's "autoincrementing `number` column" is not the primary key (line 122). SQLite autoincrements only an `INTEGER PRIMARY KEY`, so `number` would be NULL there. Make `number` the primary key with `run_id` unique, or set it as the highest number plus one under the write lock.
9. **The checkpointer's setup needs the schema.** `PostgresSaver.setup()` creates unqualified tables (`langgraph/checkpoint/postgres/base.py:47-91`), so it fails if the `resumescreener` schema doesn't exist yet. On a fresh `npm run dev`, the agent service can race the backend. `npm run seed` also drops the schema under a running service. Have `checkpoints.py` create the schema if it is missing, and have seeding run `setup()` again, or say to stop `npm run dev` before seeding.
10. **Reads hold the global lock.** Every request, reads included, takes the database-wide lock, and `list_applications` makes one query per application (`backend/main.py:185-199`). On Supabase, each dashboard poll holds the lock for about 26 round trips. Read-only endpoints don't need the lock (rule 13 covers check-then-write only).
11. **Two items from the brief are missing from the success criteria.** Phases 3 and 5 say only "`npm run check` is green", not "with `.env` moved away" as the brief's "What done looks like" requires. Phase 6 doesn't repeat the brief's "don't run UnderCover against the same project during our live runs".
12. **The service's port is fixed.** `dev:agent` hard-codes `--port 8102` (line 230), but the backend calls `RESUMESCREENER_AGENT`. If that is set to another port, they disagree.
13. **Pass the pool's sizes explicitly.** The psycopg pool defaults to `min_size=4` and `open=None`, which raises a deprecation warning (`psycopg_pool/pool.py:49-51,112-137`). Pass `open=True` and `max_size=4`.

## Review questions

- **Where is each business rule enforced?**
  - In the backend, per the plan's table at lines 67-77: the release rule in `release_decision`, idempotency in `submit_screen` and `release_decision`, and the routing read from the backend's status.
  - Gap: "never recounted once screened" isn't enforced (Important #3).
  - The dashboard repeats no rule.
- **Failure paths and their tests:** listed at lines 83-89. The checkpoint-failure and release-failure claims are wrong inside a run (Important #1). Some tests can't fail for the right reason, and three calls have no test (Important #7).
- **Is anything written twice, or is error text matched?**
  - The feedback logic and the repeat check would exist twice (Minor #5).
  - `report` "from the graph's pause" (line 192) would be a second source beside `tools.standing` reading the backend's record (`agent/tools.py:42-48`). Keep the backend's record.
  - Nothing new matches error text, provided the `tools` node detects an accepted screen by the call succeeding and not by the "Accepted:" text.
- **Do the tools sit in one module, apart from the harness?** Yes: the tools stay in `agent/tools.py`, and the nodes go in `agent/graph.py`. How the runtime reaches the tools is unspecified (Minor #6).
- **Are the instructions a goal, inputs and done?** Yes. Removing the `release_decision` bullet (`backend/instructions/screen.md:17`) removes a restated backend rule.
- **Does anything act on more than it owns?**
  - Yes: a new run's carry-on of every in-progress application, and the service's "invoke with None" on live threads (Important #2 and #3).
  - The new run also finishes an unfinished run that may still be running in another terminal. That falls under Decision 1, which should say so.

**Status transitions against every reader and writer:**
- `start_run_screening` and `in_progress_in`: broken (Important #1).
- `calculate_months`: no guard (Important #3).
- `fail_screening` and `settle`: consistent. A 409 still means "read the record".
- `to_screen` and `run_out`: unaffected, since they read only `waiting`.
- `update_todos`: unaffected.
- `finish_run`: consistent with the new rule.
- Dashboard counts and labels: the "In progress" count now includes approves waiting for release and signed-off rejections. That's fine.
- `ApplicationPage`: polls during `in_progress` (`ApplicationPage.tsx:58`), so the release shows without a reload.
- `evaluate.py`: reads only screens.
- `benchmark.py`: see Important #5 and #6.
- e2e: `dashboard.spec.ts:26` and `sign-off.spec.ts:20-26` assume the old statuses and the Release button, and are rewritten through `playAgent` as the plan says.

**Library claims checked against the installed source:**
- `interrupt()` re-runs the node from the top on resume (`langgraph/types.py:928`). Confirmed.
- `Command(resume=...)` exists (`types.py:843-867`). Confirmed.
- `StateSnapshot` has `next`, `tasks` and `interrupts` (`types.py:721-738`). Confirmed.
- With `durability="sync"`, the graph waits on each checkpoint save (`pregel/main.py:3104-3105`), so a failing `put` raises from `invoke`. Confirmed.
- `recursion_limit` counts per invoke (`_loop.py:1923`). Confirmed.
- `PostgresSaver` accepts a `ConnectionPool` (`checkpoint/postgres/__init__.py:50-65`). `setup()` runs `CREATE INDEX CONCURRENTLY` (`base.py:85-91`), which needs autocommit. `from_conn_string` uses `autocommit=True`, `prepare_threshold=0` and `dict_row`, the same settings the plan lists. Confirmed.
- `InMemorySaver` exists (`checkpoint/memory/__init__.py:34`). Confirmed.
- The psycopg pool defaults to `min_size=4` and opens implicitly (`pool.py:49-51,112`). Confirmed.
- Langfuse's handler reads `langfuse_session_id` and `langfuse_trace_name` from the metadata (`langfuse/langchain/CallbackHandler.py:478-491`). Confirmed.
- LangChain logs a callback's error and goes on unless the handler sets `raise_error` (`langchain_core/callbacks/manager.py:342-349`). Langfuse's handler doesn't set it. Confirmed.
- SQLAlchemy (`pool_size`/`max_overflow`, `options` through `connect_args`, lazy `create_engine`, `BEGIN IMMEDIATE` through pysqlite): not installed, so unverified.

## Earlier findings

None for this build: there is no `docs/reviews/DURABLE_*`. Two classes found and fixed in earlier builds come back in this design: HUMAN_REVIEW_HARNESS #1 (Important #1) and #5 (Important #3).

## Declined to judge

- The SQLAlchemy claims: the package isn't installed in `.venv`.
- Whether Supabase's session pooler honours `options=-c search_path`: probably, since the lab uses it on a psycopg connection (`labs/week2day3.ipynb:150`). The plan's Supabase MCP check verifies it.
- How quickly the pooler frees a killed client's connections during the `kill -9` check: not observable from the code.
- What `Command(resume=...)` does on a thread with no pending interrupt (line 200, "a second resume"): not traced in the source.
- Whether Langfuse nests the screener's trace under the queue agent's tool run, which has no Langfuse handler: not traced.
- Decision 2's reading of "finished by the next run": a reasonable reading of the brief, so it's the student's call.
- Whether to accept Decision 1 at all: the student's call. I reviewed only the claims made for it.
- The dashboard's wording.

## Process gaps

- **Important #1 and #3:** `PROCESS.md`'s second and sixth review questions and the agent's "For each lock, guard or rule…" check catch these at review, but planning has no step for them. Add to `PROCESS.md` Planning: "When a plan adds or widens a status, or adds a guard, list every reader and writer of that status or those rows (guards, counts, queries, endpoints) and say what each now does."
- **Important #2:** covered by the sixth review question ("acting on more than it owns"). Add a check line to the agent file: "For each dispatch on stored state (status, checkpoint), check every state it can meet, a live process's included, has a branch, and that every success criterion agrees with the table."
- **Important #4:** no rule covers it. Add to `CODE_STANDARDS.md` rule 9, or to `PROCESS.md` Rules: "An autouse fixture points every outbound address a test could reach (backend, agent service, model, tracing) at a stub or a closed port; no test can reach a process `npm run dev` starts."
- **Important #5:** no rule covers it. Add: "Settings that tests or scripts change per run (the database path or URL) are read when the engine is built in `init()`, never cached at import."
- **Important #6:** no rule covers it. Add a check line to the agent file: "When `.env` gains a variable, check every place that loads `.env` (entry points, scripts, labs) still gets only what it should."
- **Important #7:** covered by `PROCESS.md` Planning's third bullet and the agent's "Tests" check, which asks whether the state is set up so the failure does harm. Add to Planning: "Make each failure-path test fail at the harmful moment, after the step it must not undo, inside a run with another item after it."

## Verdict

Not ready to implement as written. The design is sound, but seven Important items need plan edits first, most of them a line or two each:
- the run's busy check;
- `carry_on`'s dispatch table and the service resuming only paused threads;
- a guard on `calculate_months`, and Decision 1 naming what it reverses;
- test isolation from the agent service;
- when the engine reads its settings;
- the benchmark's database;
- failure-path tests that fail at the harmful moment.

The plan's own success criteria at lines 234 and 239 cannot pass against its dispatch table, so that table must change before Phase 5 is built.
