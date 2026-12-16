# Plan review 2: DURABLE (revised PLAN_DURABLE.md against DURABLE.md), before any code

I read the revised plan, the brief, the first review (`docs/reviews/DURABLE_PLAN.md`), `docs/PROCESS.md`, `docs/CODE_STANDARDS.md`, the agent file, and every current file the plan changes: `backend/main.py`, `backend/db.py`, `backend/schemas.py`, `backend/instructions/screen.md`, `agent/screener.py`, `agent/main.py`, `agent/__main__.py`, `agent/tools.py`, `agent/api.py`, `agent/feedback.py`, `agent/forced.py`, `agent/models.py`, `conftest.py`, `scripts/benchmark.py`, `package.json`, `playwright.config.ts`, `e2e/api.ts`, `e2e/sign-off.spec.ts`, `e2e/reset-db.ts`, `ReleasePanel.tsx`, `SignOffPanel.tsx`, `ApplicationPage.tsx` and `dashboard/src/types.ts`. I also read the agent tests that matter here (`test_run_queue.py`, `stubs.py`, parts of `test_screener.py`), the test names under `backend/tests/`, and the course lab `labs/week2day3.ipynb`. I checked the library claims against `.venv` (langgraph `prebuilt/tool_node.py`, `pregel/_loop.py`, `pregel/_io.py`, `graph/state.py`; psycopg_pool `pool.py`; langchain_core `messages/tool.py`). SQLAlchemy is still not installed. I did not open `data/evals/`.

**What the revision gets right.** The first review's seven Important findings are all addressed, most of them fully:
- The busy check now ignores screened applications.
- The service resumes only a paused thread that has a sign-off.
- `carry_on` sends a screened application straight to the release step and never to the model.
- `calculate_months` is guarded.
- Decision 1 is scoped and says which test and which STATUS line it keeps.
- Tests can't reach the agent service.
- The engine is built in `init()`.
- The benchmark drops `DATABASE_URL`.
- The failure-path tests fail at the harmful moment.

Most Minor findings are fixed too. The ToolNode design checks out against the installed source (see Review questions). One design hole remains, and it comes from two of the fixes working together.

## Critical

None.

## Important

**1. An unscreened application can be left `in_progress` with no run and nothing that will ever pick it up.**

- **Where:** plan lines 40-42 ("So the backend no longer fails in-progress applications when it starts, and `finish_run` no longer fails them either"), 105, 193, 213, 266-273 and 289. Code: `backend/main.py:532-543` (`finish_run` today fails the run's in-progress applications) and `agent/screener.py:128-153`.
- **The defect:** today `finish_run` is the cleanup for an in-progress application of a finished run. The plan removes it. Decision 1 then limits a new run's carry-on to two groups: the in-progress applications of the *unfinished* run, and screened applications that aren't released (line 76). An unscreened in-progress application whose run has finished is in neither group. Several paths put an application there:
  - (a) `carry_on` fails on the stopped run's application. The plan's own failure path at line 122 is one example: the thread read fails. Others are a model error or a `RepeatedFailure` during the carry-on. Then `run_queue` finishes the old run at line 273. `carry_on`'s "one guard" (line 272) only "returns a line". The plan never says it settles the attempt the way `screen_application` does with `try_screen` and `settle`.
  - (b) Settling fails twice inside a live run, and the run then finishes normally. Before this change, `finish_run` cleaned this up, and `screener.py:136-137` documents that.
  - (c) A thread that ended at `END` with no screen (the model stopped calling tools), but whose settle never ran. Its checkpoint has no next node, which matches none of the dispatch branches at lines 54-55 and 269-270. `invoke(None)` on it runs nothing: `_loop.py:951` treats the thread as resuming, and there are no tasks to run.
- **Failure scenario:** a run is killed while it works APP-5007, which is unscreened, with a checkpoint at `tools`. The next run calls `carry_on(APP-5007)`, and the provider times out. The guard returns a line, and `run_queue` finishes the old run with "the next run carried on its applications". APP-5007 now sits `in_progress` for good: no attempt counted, no run, not screened. No later run carries it on, and the dashboard shows "In progress" indefinitely. This breaks the brief's "An application that fails with an error still goes back in the queue and starts afresh". The criterion at line 289 ("returns a line, and the next run still starts") passes without noticing.
- **The same hole in Phase 3 alone:** Phase 3 is committed with the old screener (line 203). There, Ctrl-C still calls `finish_run`, which no longer fails anything. That leaves the application stuck, and `uv run -m agent <id>` is refused because it isn't waiting.
- **Fix, two lines:**
  - Keep `finish_run` failing the run's *unscreened* in-progress applications. A screened one is refused anyway. That is safe under the new design: a Ctrl-C no longer finishes the run (line 274), and the new run finishes the old one only after carrying it on. So anything still unscreened at that point did fail.
  - Say that `carry_on` settles the way `screen_application` does: an error, or an end with no screen, calls `settle` with the error or `NO_SCREEN`.
  - Then change the criteria. Line 213 becomes "`finish_run` fails only unscreened in-progress applications". Line 289 also asserts that the application ends `waiting` with attempt 1. Add a criterion: "`carry_on` whose model raises leaves the application waiting with attempt 1." With the first part of the fix, `test_run_queue.py:418-426` also stays green through Phase 3.

## Minor

1. **Two processes can resume one thread, which contradicts plan line 49.**
   - The race: a sign-off lands after the interrupt is saved but before the screener's re-read (line 50). The service sees "paused, with a sign-off" and resumes. The screener's re-read also sees the sign-off and resumes. A new run's carry-on can race the service in the same way.
   - Why it's mostly harmless: `release_decision` is idempotent and `sign_off` doesn't pause again on a rerun. What does happen twice: the `release` node's `record_step` (two `release` steps on the record), and two writers on one thread.
   - Fix: have `release_decision` write the `release` step itself, in its own transaction, only when it releases. That also removes the failure path at line 121 and its test. Then narrow line 49's claim.
2. **The plan says the service resumes something it leaves alone (line 119).** If the `sign_off` node's read fails, the thread isn't paused at an interrupt: its latest checkpoint has `next == ("sign_off",)` and no interrupt. Under lines 49 and 265, the service leaves it. Only the next run, through the "screened → release" branch, releases it. Correct line 119, and add it to Known limits.
3. **"Straight to the release step" must not go through the graph when there's no checkpoint.**
   - On a thread with no checkpoint, `is_resuming` is false (`_loop.py:951`), so a `Command` is mapped as the graph's input to `START` (`_loop.py:1152`, `graph/state.py:1356`).
   - On a thread whose `next` is `("tools",)`, `Command(goto="release")` also runs the pending `tools` task.
   - Fix: the screened branch calls the release function directly, the same one the `release` node uses. That is what line 284 tests.
4. **"A second resume releases nothing more" (line 247) passes for the wrong reason.** On a thread that has reached `END`, `Command(resume=...)` writes only the RESUME value, and no node runs (`_io.py:74-75`). So this test never reaches the backend's idempotency. To cover the real case, resume twice from the paused checkpoint (pass its `checkpoint_id`).
5. **The service's resume failing has no criterion.** Line 124 lists it with "Test.", but nothing in Phase 5's criteria (lines 281-292) tests it.
6. **A run can't tell which applications are its own.** "Every in-progress application of the unfinished run" (lines 76 and 273) needs each application's `run_id`, but neither `Application` nor `ApplicationSummary` returns it (`backend/schemas.py:132-155`). The only list a run has is `Run.started`, which also holds applications that failed back to waiting and were later started alone (`begin` sets `run_id = None`, `main.py:266-270`). If you filter by `started`, a new run takes over that live solo screen, which line 276 rules out. Fix: return `run_id` on the application, or have the run list its in-progress applications.
7. **Known limits leave out two takeovers.**
   - `uv run -m agent <id>` now carries on any in-progress application (line 277), so it also takes over a live screen in another terminal or a live run's current application. Today `start_screening` refuses that (`test_screener.py:275-280` is the refusal test).
   - Under Decision 1 a run now *does* release screened solo applications, so `docs/STATUS.md:14` ("It never touches an application screened alone in another terminal") needs the plan's narrower wording from line 276 (PROCESS.md, Improving, step 4).
8. **The checkpointer is shared across tests.** One `InMemorySaver` per process (line 69) is shared by every test, and existing tests use fixed thread ids (`"t0"`, `"t"`: `test_run_queue.py:292,435`, `test_screener.py:276`). A carry-on test can then find another test's checkpoint on a fresh database. Fix: an autouse fixture gives each test a fresh saver.
9. **The plan's fixture doesn't cover the model that rule 14 names.** Rule 14 lists "model" among the addresses the autouse fixture must point at a stub or nothing. Line 139's fixture removes only `DATABASE_URL` and the Langfuse keys. Once `models.py` stops loading `.env`, an `OPENROUTER_API_KEY` exported in the shell still reaches OpenRouter if a test forgets its `llm`. Add `OPENROUTER_API_KEY`, `MODEL_BASE_URL` and `MODEL_API_KEY` to the fixture.
10. **`ask` can't be reused as it stands.** `ask` takes a `ModelRequest` (`agent/forced.py:51-60`). The graph's `agent` node has none, so "its `ask` stays" (line 241) needs a new signature: the model, the system message, the messages and the draft.
11. **Phase 3 doesn't say which agent tests it changes.** It is committed with the old screener, yet `test_screener.py:270` asserts that an unreleased approve is `decided`, and under Phase 3 it stays `in_progress`. Name that test, and `test_run_queue.py:426` unless Important 1's fix is taken, under Phase 3.

## Review questions

- **Where is each business rule enforced?** In the backend, per plan lines 83-95:
  - The release rule and refusing a hold are in `release_decision`.
  - Idempotency is in `submit_screen`, `release_decision` and `calculate_months`.
  - "Never failed once screened" is in `fail_screening`.
  - The graph only reads the status in `after_tools` and the sign-off in `sign_off`, and applies no rule. The dashboard repeats none.
- **Failure paths and their tests:** lines 112-125, with criteria at 144, 211, 214, 251-252 and 289.
  - The carry-on failure leaves an orphan (Important 1).
  - The service's resume failure has no criterion (Minor 5).
  - "A second resume" is vacuous (Minor 4).
  - The rest fail at the harmful moment, inside a run with a second application, and assert that it starts.
- **Is anything written twice, or is error text matched?**
  - The feedback text and the repeat check become one helper (line 241).
  - `after_tools` tells an accepted screen apart by the `ToolMessage`'s status, not its text: `feedback.py:73-75` sets `status="error"` on every refusal and malformed call, and a success defaults to `"success"` (`langchain_core/messages/tool.py:81`). It should look through every `ToolMessage` from the last `tools` step, since `submit_screen` may share a turn with other calls.
  - The repeat check compares the helper's own feedback text, as `feedback.py:70` does today.
  - The `release` step could be recorded twice (Minor 1).
- **Do the tools sit in one module, apart from the harness?** Yes. The tools are in `agent/tools.py`, with `release_decision` removed. The nodes are in `agent/graph.py`, the service in `agent/service.py`, and the checkpointer in `agent/checkpoints.py`.
- **Are the instructions a goal, inputs and done?** Yes. Line 240 drops `screen.md:17`, which restated a backend rule, and "Done" becomes the accepted screen.
- **Does anything act on more than it owns?**
  - Decision 1's carry-on of screened, unreleased applications is safe: no model calls, idempotent backend calls.
  - What remains: the run's membership read from `started` (Minor 6), `uv run -m agent <id>` taking over a live screen (Minor 7), and the double resume (Minor 1).

**The dispatch table, state by state** (plan lines 48-55):

| State | Branch |
|---|---|
| waiting, `waiting_for_sign_off`, decided, left for a recruiter | left alone ✓ |
| in progress, screened, paused with a sign-off | resume ✓ |
| in progress, screened, not paused | release ✓, but see Minor 3 on how |
| in progress, unscreened, checkpoint with a next node | `invoke(None)` ✓ |
| in progress, unscreened, no checkpoint | start ✓ |
| in progress, unscreened, checkpoint with no next node | **none** (Important 1c) |
| a live process on the same thread | covered for the service; for a new run and the CLI, only partly in Known limits (Minor 7) |

- The success criteria at lines 282-284, 287 and 288 agree with the table.
- The existing `test_run_queue.py:289-298` holds under the scoping: APP-5003 is unscreened, so a new run doesn't touch it.

**Status readers and writers:**
- The changed busy check is consistent: `in_progress_in`'s only other caller, `finish_run`, changes too.
- `calculate_months`' other writer, `fail_attempt`, is refused for a screened application. `db.init` no longer writes, and seeding resets everything.
- `reader()` without the lock is fine: no endpoint that writes depends on a lock-free read, and the agent's own checks are covered by the backend's idempotent calls.

**Library claims checked against the installed source:**
- `ToolNode` passes the graph state to the wrapper as `request.state`, the state dict with `messages` (`tool_node.py:827`, `:1066-1071`, `:1365`). Confirmed.
- `ToolNode` builds `ToolRuntime(context=runtime.context)` on every call (`:828-838`). The context comes from each `invoke(..., context=...)` (`pregel/main.py:2733`), so it reaches the tools only if every invoke and resume passes it, as line 225 says. Confirmed.
- A `RepeatedFailure` raised from the wrapper propagates out of `invoke`. The wrapper's exception goes to `_handle_tool_error` with the default `_default_handle_tool_errors` (`:775`, `:1090-1096`), which re-raises anything that isn't a `ToolInvocationError` (`:405-413`). Confirmed, provided `handle_tool_errors` stays at its default. Setting it to `True` would turn the error into a `ToolMessage`.
- A `Refused` from a tool reaches the wrapper's `handler()` call the same way (`:1011-1034`), so the existing `except api.Refused` still works. Confirmed.
- `ConnectionPool(min_size=1, max_size=4, open=True)` is valid, and `open=True` avoids the implicit-open deprecation warning (`psycopg_pool/pool.py:43-64`, `:112-116`, `:131-137`). Confirmed.
- `interrupt()`, `Command(resume=...)`, `durability="sync"`, `PostgresSaver` on a pool, `InMemorySaver`, and Langfuse's `langfuse_session_id` and `langfuse_trace_name`: confirmed in the first review, and nothing changed them.
- SQLAlchemy (`pool_size`/`max_overflow`, psycopg `options` through `connect_args`, a lazy `create_engine`, `BEGIN IMMEDIATE` through pysqlite): **unverified**, because it isn't installed. The plan itself now says to check these before writing the engine (line 150).

**The process changes since the first review:**
- `PROCESS.md` Planning: the harmful-moment clause is merged into the existing failure-path bullet, and the readers-and-writers bullet is new. Both are correct, and neither duplicates anything. The Reviewing questions and the agent's "Tests" check line ask the same things at review time, which is fine.
- `CODE_STANDARDS.md` rule 14: correct in intent, with two problems.
  - It joins two rules with "and": tests reaching no live process, and when settings are read.
  - It names this instance ("built in `init()`", "the engine") rather than the class. The checkpointer, for one, is configured by `DATABASE_URL` too.
  - Suggested wording: "14. Tests reach no live process: an autouse fixture removes or stubs every outbound address and key a test could reach (database, agent service, model, tracing), and settings a test or script changes per run are read when they are used, never cached at import."
  - It partly overlaps `PROCESS.md` Rules' "Tests never call a model", which is acceptable.
- The agent file's two new Check lines (the dispatch on stored state, and `.env` gaining a variable) are correct. Neither duplicates an existing line.

## Earlier findings (docs/reviews/DURABLE_PLAN.md)

- **Important 1, the busy check:** fixed (lines 38, 92, 101, 177; criteria 211 and 251).
- **Important 2, the dispatch table:** fixed. The service resumes only a paused thread with a sign-off (49, 265), anything not in progress is left alone (52), a screened application goes to the release step (53), one saver per process (69), and the re-read is in place (50, 237). What's left is the branch for a checkpoint with no next node, and the outcome handling (Important 1). The line 49 claim and line 119 are Minors 1 and 2.
- **Important 3, the months guard and Decision 1:** fixed (46, 74-78, 178, 210, 288). A STATUS wording follow-up remains (Minor 7).
- **Important 4, tests calling the agent service:** fixed (70, 186, 214-215).
- **Important 5, when the engine reads its settings:** fixed (61, 151-152, 166).
- **Important 6, the benchmark on Supabase:** fixed (137, 145).
- **Important 7, failure-path tests:** fixed (112-125, 251-252). What's left is Minors 4 and 5.
- **Minor 1, the step limit:** fixed. Documented at 233 and 307.
- **Minor 2, Ctrl-C:** fixed. Documented at 306.
- **Minor 3, the `release` step kind:** fixed (191).
- **Minor 4, carrying on before the early return:** fixed (273, 286).
- **Minor 5, one feedback helper and dropping `stop_on_repeat`:** fixed (241).
- **Minor 6, how the tools get their runtime:** fixed. `ToolNode` builds it, verified above.
- **Minor 7, a stub model for `carry_on`:** fixed (224, 272).
- **Minor 8, `runs.number`:** fixed (160).
- **Minor 9, the schema for the checkpointer and seeding:** fixed (161, 234).
- **Minor 10, reads holding the lock:** the lock part is fixed (59, 156). One query per application was left deliberately.
- **Minor 11, the brief's missing criteria:** fixed (218, 292, 309).
- **Minor 12, the service's port:** fixed (265).
- **Minor 13, the pool's sizes:** fixed (234), verified above.
- **Review-question item, the report from the graph's pause:** fixed. The report is built from `tools.standing` (239).

## Declined to judge

- The SQLAlchemy claims: not installed in `.venv`.
- Whether the Supabase MCP server's own query connection counts toward the 12 postgres connections in the live check: depends on the role it connects as, which isn't visible from the code.
- Two processes racing `CREATE SCHEMA IF NOT EXISTS` (the backend and the checkpointer, on a fresh `npm run dev`): a Postgres concurrency behavior I didn't trace.
- What happens to the in-flight checkpoint when `KeyboardInterrupt` is raised inside a node's worker thread: not traced through the pregel runner. The `kill -9` live check is the real test.
- Whether to accept Decision 1 and Decision 2: the student's call. I reviewed only their claims.
- Whether Supabase's session pooler honours `options=-c search_path`: the lab does the same (`week2day3.ipynb:150`), and the plan's MCP check verifies it.
- The dashboard's wording.

## Process gaps

- **Important 1:** no rule covers removing a cleanup. The new Planning bullet covers adding or widening a status or a guard, not taking one away. Merge into that bullet: "When a plan adds or widens a status, adds a guard, or removes a cleanup, list every reader and writer of that status or those rows and say what each now does; for a removed cleanup, name what now clears each state it used to clear." The new agent Check line on dispatches already catches the missing branch (1c) at review.

## Verdict

**Not ready to implement as written. The edit it needs is small.**
- Important 1 needs a two-line plan change: `finish_run` keeps failing unscreened in-progress applications, and `carry_on` settles on an error or an end with no screen, as `screen_application` does. Its criteria change with it (lines 213 and 289, plus one new one).
- Phases 1 and 2 don't depend on it and could start now. Phases 3 and 5 should wait for the edit.
- The Minors are each a line or two. Minors 1, 3 and 6 are the ones most worth folding in before Phase 4, since they decide where the release step is recorded and how a run finds its own applications.
