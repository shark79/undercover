# Code review: DURABLE Phase 4, the screener as a LangGraph graph

I read the diff (`/private/tmp/claude-501/s/867049544944/scratchpad/durable_4.diff`) and every file it touches in full: `agent/graph.py`, `agent/checkpoints.py`, `agent/screener.py`, `agent/feedback.py`, `agent/forced.py`, `agent/tools.py`, `agent/main.py`, `backend/instructions/screen.md`, `backend/schemas.py`, `conftest.py`, `agent/tests/stubs.py`, `test_graph.py`, `test_checkpoints.py`, `test_screener.py`, `test_run_queue.py`, `test_tracing.py`, the last test in `backend/tests/test_durable.py`, and `docs/STATUS.md`. I also read `agent/api.py`, `agent/tracing.py`, `backend/main.py:341-645`, `AttemptPanel.tsx`, all of `docs/PLAN_DURABLE.md`, `CODE_STANDARDS.md`, `PROCESS.md`, the earlier DURABLE reviews, and the lab's graph cells (`labs/week2day3.ipynb`).

I checked the library behaviour against the installed source:
- `langgraph/prebuilt/tool_node.py`: lines 383-391, 956-1012, 1014-1067 and 821-824.
- `langgraph/pregel/_runner.py`: lines 574-613.
- `langgraph/pregel/_loop.py`: lines 742-749.
- `langgraph/pregel/main.py`: lines 1246, 1259 and 2968.
- `langgraph/graph/state.py`: line 1624.
- `langgraph/_internal/_config.py`: lines 322-409.

I ran nothing, so the check results are yours. I did not open `data/evals/`.

**The graph is correct.** It follows the lab's shape. The lab's agent, tools, decide, approval and pay become `agent`, `tools`, `route`, `sign_off` and `release`. Every routing decision reads the backend's status. Nothing that writes sits before `interrupt()`. Each dispatch covers every state it can meet. Both of your changes to the plan are right (see "Your two changes" below). The findings are:
- one plan that wasn't updated for change 1;
- four tests that pass for the wrong reason or test less than their name says;
- one step kind the API still lets anyone forge;
- one stale docstring and STATUS line.

## Your two changes from the plan

**1. `route` as a node: correct, and needed.** I traced what you saw in the source:
- A conditional edge runs as one of its node's writers, inside the node's task (`state.py:1624`).
- When the edge raised, the task failed. `commit` then saved the task's writes so far, the tool messages, next to the ERROR (`_runner.py:595-603`).
- On the next invoke, `_reapply_writes_to_succeeded_nodes` adds back every write that isn't an error (`_loop.py:745-749`). Tasks that have writes are not run again (`main.py:2968`), and `get_state().next` lists only tasks without writes (`main.py:1259`).
- So the tools step counted as done, with no branch write: no next node, and `invoke(None)` did nothing.

`route` returns a `Command` and writes nothing before its read. So when the read fails, its task holds only the ERROR, and the next invoke runs it again. `test_a_failed_read_after_the_screen_leaves_it_and_the_run_goes_on` would fail under the old edge design, because `carry_on_thread` would release nothing. The other edges (`after_agent`, `after_tools`) are pure checks on the saved messages and can't raise.

**2. `AgentStepKind`: correct for `start` and `release`.**
- `NewStep.kind` can no longer be `start` or `release`.
- The backend's own `add_step` calls (`main.py:300`, `:500`, `agent_service.py:26`, `db.py:229`) don't go through `NewStep`.
- `Step.kind` is the full `StepKind`, so `list_steps` still serialises them.
- The test takes its cases from its own list, not from the guard's literal, so it fails if either kind is let back in.
- Nothing in `agent/` or `e2e/` posts `start` or `release`. `e2e` posts only `read`, `tool_call` and `tool_result`.
- One kind with the same problem is left: see Minor 1.

## Critical

None.

## Important

**1. The plan still describes the `after_tools` edge that change 1 replaced** (`docs/PLAN_DURABLE.md:22`, `:26`, `:102`, `:137`, `:252`, `:273`).
- **The defect:**
  - Line 22 still says "There are four nodes: `agent`, `tools`, `sign_off` and `release`".
  - Line 26 says "the `after_tools` edge reads the application".
  - The rule table at line 102 says "read by the `after_tools` edge".
  - The failure path at 137 and the criterion at 273 say "the `after_tools` read".
  - Line 252 says `after_tools` goes "to `sign_off`, `release` or `END` by the application's status".
  - The code has five nodes, and `after_tools` reads nothing (`agent/graph.py:128-130`). `docs/STATUS.md:17` was updated, but the plan was only ticked.
- **Why it matters:** PROCESS says "A design the plan prescribed is reviewed too: if the plan was wrong, say so and fix the plan". Improving step 4 says to update every line in `docs/` that states a changed recovery. The plan was wrong here: the edge design leaves a failed read with no next node. Phase 5's `carry_on` and its review work from this plan. The plan never mentions that a checkpoint can now stop with `next == ("route",)`, or why that state must run again rather than be settled. A reader of line 26 would expect the opposite.
- **Fix:**
  - Rewrite lines 22, 26, 102, 137, 252 and 273 to match the code: five nodes, a `route` node that returns `Command(goto=...)`, and `after_tools` as a pure check.
  - Add one line on why: a failed edge leaves its node's writes saved and no next node, while a failed node runs again.
  - In "Who carries on what", note that "unscreened with a checkpoint that has a next node" can't be `route`: `route` is only reached after an accepted screen, which the "screened" branch handles.

## Minor

1. **`error` is still a kind anyone can record through the API, and the dashboard shows it as the reason an attempt failed** (`backend/schemas.py:209`, `dashboard/src/components/AttemptPanel.tsx:8`, `:18-21`).
   - The agent never records an `error` step. The only writers are the backend's `fail_attempt` (`db.py:229`) and `agent_service.py:26`. Nothing in `agent/` or `e2e/` posts one.
   - `AttemptPanel` shows the detail of the last `error` step as the reason for the failed attempt.
   - **Failure scenario:** `POST /api/applications/APP-5001/steps {"kind":"error","detail":"Rejected for gaps"}` after a real failure replaces the reason a recruiter reads. This is the same class of forgery as the `release` step your schema comment rules out.
   - **Fix:** drop `error` from `AgentStepKind`, say so in the comment, and add `"error"` to the test's parameters at `test_durable.py:246`.

2. **The second resume isn't shown to reach the backend's release** (`agent/tests/test_graph.py:100-106`).
   - The plan criterion (line 269) says the second resume "reaches the backend's release again, which returns the application".
   - The test asserts only that `released_at` is unchanged and that there is one `release` step. Both also hold if the second invoke runs no node, which is the vacuous case DURABLE_PLAN_2 Minor 4 warned about.
   - From `_loop.py`, I expect the fork to rerun `sign_off` and `release`, but the test doesn't prove it.
   - **Fix:** wrap `api.release_decision` with a counter and assert it was called twice.

3. **"A sign-off saved before the pause" never reaches the `sign_off` node** (`test_graph.py:109-121`).
   - `signed_on_the_way` signs off on the first read that sees `waiting_for_sign_off`. That is `route`'s read, and it then returns a fresh `real(...)` record, which is now `in_progress`.
   - So `route` goes straight to `release`, and the check at `graph.py:144` ("unless it is already saved") is never the branch that skips the pause. That is the gap this test is named for: a sign-off landing between `route`'s read and `sign_off`'s.
   - The check is covered only incidentally, by the read counts in `test_graph.py:130-153` and `:292-312`.
   - **Fix:** sign off on that first read, but return the record from before the sign-off (`return record`). Then `route` goes to `sign_off`, which finds the sign-off. Assert one waiting read, no interrupt, and one release.

4. **The same-turn test can't fail if `screen_accepted` looked only at the last message** (`test_graph.py:316-331`).
   - `submit_screen` is the second call. `ToolNode` returns results in call order (`tool_node.py:821-824`, `executor.map`), so the last `ToolMessage` is the screen's result.
   - A naive `messages[-1]` check would pass. The plan asks for the scan of every `ToolMessage` in the step precisely because the screen may not be last.
   - **Fix:** put `submit_screen` first and `calculate_score` second.

5. **The `sign_off` read-failure test is outside a run, and half of its ticked criterion isn't checked** (`test_graph.py:292-312`; plan line 274).
   - The plan's "Failure paths" says each test runs "inside a run with another application after it, asserting that the next application starts". This one screens alone.
   - The criterion's second sentence, "Signed off, it is released by the next `carry_on`", is ticked. Nothing tests it, and `carry_on` is Phase 5.
   - **Fix:**
     - Run the test through `run_two` with a rejection first.
     - Then sign off and call `carry_on_thread`. That reruns `sign_off`, which reads the sign-off and releases. Assert `decided`.
     - Or untick the second sentence until Phase 5.

6. **The screener's docstring and STATUS line 18 say Ctrl-C keeps the attempt, but inside a run it doesn't yet** (`agent/screener.py:117-118`, `docs/STATUS.md:18`).
   - Both say a stop leaves the application in progress "for the next run to carry on".
   - In a run, `run_queue` catches `KeyboardInterrupt` and calls `finish_run` (`agent/main.py:65-69`). That fails the unscreened application (`test_run_queue.py:419-427` asserts waiting, attempt 1). And no run carries anything on until Phase 5.
   - STATUS line 16 has the run case right, so the two lines disagree.
   - **Fix:**
     - Docstring: "A stop is not caught here: alone, the application stays in progress with its thread; in a run, `run_queue` still finishes the run and fails it (until durable phase 5)."
     - STATUS line 18: add "alone".
     - STATUS line 109, "The screener's closing reply can contain markdown", is now true only when the screener ends without a screen. Say so.

## Review questions (docs/PROCESS.md, Reviewing)

- **Where is each business rule enforced?**
  - In the backend.
  - Where the graph goes after a screen comes from the status read in `route` (`graph.py:132-140`), and the sign-off check from the record in `sign_off` (`:142-146`).
  - The release rule and its step are in `release_decision` (`main.py:479-501`).
  - The graph only reads. `screen.md`'s "Done" no longer restates the release rule.
- **Failure paths and their tests:**
  - **A failed release:** `test_graph.py:222-236`.
  - **A failed checkpoint `put` after the screen:** `:239-265`.
  - **A failed `route` read:** `:268-289`.
  Each of these three runs inside a run with a second application, and then carries the first on.
  - **A model error:** `:186-198`.
  - **A stop:** `:156-183`.
  - **The same failure twice across a restart:** `:333-346`.
  - **The `sign_off` read:** tested, but not inside a run (Minor 5).
  - **Cleanup:** after any error, `settle` reads the record. A screened application's `fail_screening` is refused with 409 (`main.py:346-349`).
- **Is anything written twice, or is error text matched?**
  - The feedback text is one helper, `run_with_feedback` (`feedback.py:47-65`), used by both agents.
  - The repeat check compares two `ToolMessage`s from that helper by name and text. It matches no backend text.
  - `steps`, `label` and `RESULT_LIMIT` moved to `graph.py`, with no copy left behind.
  - `release()` is the single function Phase 5's `carry_on` will reuse.
- **Do the tools sit in one module, apart from the harness?**
  - Yes. The six screener tools are in `agent/tools.py`.
  - The nodes, wrapper and recording are in `agent/graph.py`, and the checkpointer is in `agent/checkpoints.py`.
  - The context is passed on every invoke and resume (`screener.py:46-52`), as `ToolNode` builds `ToolRuntime` from `runtime.context` (`tool_node.py:806-816`).
- **Are the instructions a goal, inputs and a definition of done?** Yes. `screen.md:14-16` says done is the accepted screen, and that the release comes after. No rule is restated.
- **Does anything act on more than it owns?**
  - No. The screener resumes only its own thread, and only after reading that the sign-off is saved (`screener.py:48-52`).
  - The double-resume race the plan accepts is harmless, because the release is idempotent.
  - A screener run inside the queue agent's tool gets its own root checkpoint namespace: an explicit `thread_id` drops the ambient configurable (`_config.py:355-367`). So its checkpoints don't sit under the queue task's namespace, where a later process couldn't find them.

**Other checks from the agent file:**
- **Dispatch on stored state:** `route` meets `waiting_for_sign_off`, `in_progress` (an approve, a K4 rejection, or a signed-off rejection) and `decided` (a hold, or already released). Each has a branch. `waiting` and `left_for_recruiter` can't follow an accepted screen. `run_graph` handles paused and not paused, and signed and not signed.
- **Wrapper exceptions:** with the default `handle_tool_errors`, a `Refused` from a tool is re-raised to the wrapper's `handler()` (`tool_node.py:993-1003`, `:383-391`). A `RepeatedFailure` or `ConnectError` from the wrapper is re-raised out of the node (`:1056-1061`). Both are confirmed.
- **Parallel tool calls:** every call's `request.state` is the state at the start of the node, so `repeats` compares against the previous step's last `ToolMessage`. Two failures within one turn don't count as a repeat, which matches the old middleware.
- **`@cache` on `checkpointer()`:** there is no race on the first build in a run. A second `screen_application` in the same turn is refused at its start (`in_progress_in`) before it reaches `graph.build`.
- **An existing database:** no backend columns changed. On Supabase, `setup()` creates the checkpointer's tables in `resumescreener` the first time, and `npm run seed` drops them with the schema. STATUS line 5 already says to stop `npm run dev` first.
- **`.env`:** nothing new. `DATABASE_URL` is read when `checkpointer()` is first called, never at import (rule 15). The benchmark drops it before any screen. The autouse fixture removes it, and the cache is cleared before each test.
- **Guard tests:** the step-kind test uses its own list (fine). `test_checkpoints.py` doesn't assert `row_factory` or `open=True`. That is too small to count.

## Earlier findings

- **DURABLE_3_FIX Minors 1 and 2:** fixed. The `fail_if_in_progress` docstring (`screener.py:67-71`) and STATUS lines 18 and 21 match.
- **The security review of the Phase 3 commit (a forged `release` step):** fixed by change 2. `error` is the same class of problem (Minor 1).
- **DURABLE_PLAN_2, the Minors moved to later phases:**
  - Minor 4 (a second resume from the paused checkpoint): the test now resumes from `checkpoint_id`, but doesn't prove the backend is reached (Minor 2 above).
  - Minor 8 (a checkpointer shared across tests): fixed, with `fresh_checkpoints` (`conftest.py:63-66`).
  - Minor 10 (`ask`'s signature): fixed. It is now `ask(model, system, messages, draft)` (`forced.py:47-59`).
  - Minor 3: Phase 5. `release()` exists for `carry_on` to call directly.
  - Minor 2 (the service leaves a thread whose `sign_off` read failed): the test exists, and the Known limit is due in Phase 6.
  - Minors 5 and 7: Phases 5 and 6.
- **DURABLE_PLAN Minor 5 (one feedback helper, no `stop_on_repeat`):** done.
- **DURABLE_1, DURABLE_2, DURABLE_3 and their fix reviews:** all closed. Nothing in this stage reopens them.

## Declined to judge

- **Whether `PostgresSaver` can serialise the `KeyboardInterrupt` that `commit` saves as an ERROR write** (`_runner.py:597`). On memory it works. On Supabase I didn't trace the serializer. Phase 6's kill check uses `kill -9`, not Ctrl-C.
- **Whether Supabase's pooler honours `options=-c search_path`:** the lab does the same, and Phase 6's MCP check verifies it.
- **Two processes running `setup()` or `CREATE SCHEMA IF NOT EXISTS` at once** (the CLI and, from Phase 5, the service): a Postgres concurrency question I didn't trace.
- **psycopg_pool's worker threads when the CLI exits:** not traced, and nothing on the screening path depends on it.
- **The naming in `graph.py`:** the `release` node runs `release_decision`, which calls `release`. That is legible, and a matter of taste.

## Process gaps

- **Important 1:** PROCESS "Improving" step 4 already covers it: "When a phase or a fix changes how a rule or a recovery behaves, update every line in `docs/` … that states it". This is the third time a stage has missed syncing the docs (DURABLE_2 I1, DURABLE_3 I1 and I2). This time the build departed from the plan, and the plan was only ticked. Make it part of ticking. In PROCESS "Implementing" step 4, change "Tick off its criteria in `docs/PLAN.md`" to "Tick off its criteria in `docs/PLAN.md`, and rewrite every plan line the build departed from (design, rule table, failure paths, criteria), saying why".

## Verdict

**Ready to tick Phase 4 and commit once Important 1 is fixed.** It is a plan edit, with no code involved. The graph, the checkpointer, the feedback wrapper and both of your changes are correct, and they hold against the installed LangGraph source. The Minors are a test or a line each:
- Minors 2 to 5 make four tests able to fail.
- Minor 1 closes the last kind that can be forged.
- Minor 6 is wording.

Fold them in with the plan fix, then run the review agent again on the fixes, as PROCESS asks after an Important finding.

## What was done

- Important 1: the plan describes five nodes, the `route` node that reads the status and returns `Command(goto=...)`, and `after_tools` as a pure check, with why (a failed edge leaves its node's writes saved and no next node; a failed node runs again). The rule table, the failure path and the criterion say `route`, and "Who carries on what" says a next node can't be `route` for an unscreened thread. Process gap: PROCESS "Implementing" step 4 now says to rewrite every plan line the build departed from when ticking.
- Minor 1: `error` is out of `AgentStepKind`, and the forged-step test covers it.
- Minor 2: the second resume is counted reaching `release_decision` (two calls, one release, one step).
- Minor 3: the sign-off lands after `route`'s read, so the `sign_off` node finds it and doesn't pause; one waiting read, no interrupt, one release.
- Minor 4: `submit_screen` is first in the turn. With `screen_accepted` changed to look only at the last message, the test fails; restored, it passes.
- Minor 5: the `sign_off` read failure runs in a run with a second application after it, which is screened; then, signed off, invoking the thread again releases it.
- Minor 6: the screener's docstring and STATUS say what a stop does alone and in a run, and the markdown limit applies only to a screen that ends without one.
- `npm run check` with `.env` moved away: ruff, pyright, pytest 209 at 99% and vitest 44 green. Playwright failed 1 of 9 in the first run (44 s against the usual 18 s; the failure's artifacts weren't kept) and passed 9 of 9 in four reruns, three alone and one in a full `npm run check`. It is noted as a flaky test to watch; no e2e file changed in this phase.
