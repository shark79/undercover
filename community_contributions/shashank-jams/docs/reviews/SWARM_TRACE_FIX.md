# Review: SWARM_TRACE_FIX, fixes for the SWARM_TRACE findings

**Stage:** the fixes for SWARM_TRACE.
- **Important 1:** `experiments.stored_result(copy_id, run_id, scores)` now returns `"session_id": run_id` and `"observation": f"screen {copy_id}"`. `upload` passes the run's id, the test asserts both fields, and `STATUS.md` and `PLAN_SWARM.md` describe the new link.
- **Minor 1:** `screener.config_for` now pins `max_concurrency = len(tools.SCREENER_TOOLS)`, with a new test.
- Both proposed Check lines are in the agent file.

**Reviewed against:** `docs/reviews/SWARM_TRACE` (my previous report), `docs/PLAN_SWARM.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` "Reviewing", and the agent file.

**How:**
- I read `/private/tmp/claude-501/s/867049544944/scratchpad/trace_all.diff`.
- In place, I read `agent/experiments.py`, `agent/screener.py:28-39`, `agent/tests/test_experiments.py:60-118` and `agent/tests/test_dispatcher.py:553-571`.
- I grepped the folder (outside `.venv` and `node_modules`) for every reference to the old per-copy session, and read `docs/DEMO_DURABLE.md` in full.
- The library behaviour is the installed LangGraph 1.2.24 and langchain_core in this folder's `.venv`.
- `npm run check` (pytest 367, vitest 81, Playwright 15, exit 0) and the check that the new test fails with the pin removed are the caller's results. I can't run them.

## Strengths

- **Important 1 is fixed.**
  - The experiment item now names the evaluation's session and the screen's observation. The session is `run["run_id"]` in both `experiments.upload` (`experiments.py:67-68`) and `tracing.traced_run` (`tracing.py:67`), the same id.
  - The observation is `screen <copy id>`, which is how `tracing.traced` names a nested screen (`tracing.py:41`).
  - `test_experiments.py:106-107` asserts both against the evaluation's own run id and copy number. Passing the copy id, the thread id or the old format would fail it.
- **No reference to the old per-copy session is left where it is now wrong.**
  - In code, tests and dashboard, the only `<application id>-<thread id>` session left is `tracing.traced` (`tracing.py:45`) and its tests (`test_tracing.py:80-100`). That is a screen outside a swarm, which is still true.
  - `STATUS.md:23` (experiments), `STATUS.md:26` (tracing), the Known-limits line and `PLAN_SWARM.md:43` now describe the new link, and PLAN_SWARM notes the old session as changed after Phase 5.
  - `docs/DEMO_DURABLE.md:52-57` still describes per-attempt sessions `<application id>-<thread id>`. Every screen in that guide runs alone (`uv run -m agent APP-5011`, `screen_alone`), so it is still right.
  - `PLAN_SWARM.md:146` ("the screen's Langfuse metadata carries its session id and `langfuse_tags`") is still true of the metadata `traced` builds.
- **Minor 1 is fixed, and the pin overrides what the screen inherits.**
  - In `ensure_config` (`langgraph/_internal/_config.py:351-358`, `:386-422`), the inherited `var_child_runnable_config` values go in first. An explicit non-empty key in the passed config then replaces them.
  - So the screener's own `max_concurrency` (6) wins over the swarm's N. It reaches `ToolNode` through `get_executor_for_config` (`langgraph/prebuilt/tool_node.py:843`, `langchain_core/runnables/config.py:660-675`).
- **A screen run alone isn't changed in a way that matters.**
  - Before, a screen alone got `ContextThreadPoolExecutor(max_workers=None)`, Python's default of `min(32, cpu_count + 4)`, at least 5 and on most machines 8 or more. Now it gets 6.
  - The only thing that reads `max_concurrency` in the screener is the `ToolNode`'s executor. Its graph runs one node per step, and neither `bound.invoke` nor `force_screen` batches.
  - The only change: a turn with more than six tool calls (several `read_sections`, say) runs its seventh once one of the first six finishes. These are short local backend calls, and `record_step` already queues them on the write lock. No result changes, and there is no deadlock risk, since no tool submits to that executor.
  - Every other caller of `config_for` (`get_state` in tests, `docs/DEMO_DURABLE.md:26,83`) ignores the key.
- **The new test can fail.** With the pin removed, `config_for` returns no `max_concurrency`, so `seen == {None}` and `set(seen) == {6}` fails, as the caller checked. `assert seen` guards against a run that never reached `config_for`. It patches `screener.config_for`, the name `run_graph` looks up at call time (`screener.py:73`), so the spy is really on the path.
- **Both Check lines are in the agent file** (`code-review-agent.md:51-52`), each written for its class of mistake.

## Critical

None.

## Important

None.

## Minor

1. **`agent/experiments.py:56` and `agent/tracing.py:41`: the screen's observation name is written twice, and no test ties the two together.**
   - **Defect:**
     - The experiment's link is correct only while `f"screen {copy_id}"` in `experiments.py` matches `f"screen {application_id}"` in `tracing.traced`.
     - `test_experiments.py:107` compares the output with a third literal, `f"screen E{number}-APP-5001"`. The `evaluated` fixture runs the evaluation with no Langfuse keys and no handler, so nothing checks that an observation of that name exists in the evaluation's trace.
     - This is the PROCESS "Reviewing" question "Is any ... wording ... written twice?", and the class of mistake behind SWARM_TRACE Important 1.
   - **Failure scenario:** someone renames the screen's run name in `tracing.py` (to `screener <id>`, say), and `test_tracing.py:166,177` are updated with it. `test_experiments.py` stays green, and every experiment item again points at an observation that doesn't exist.
   - **Fix:** either:
     - add `def screen_name(application_id: str) -> str` to `tracing.py` and use it at `tracing.py:41` and `experiments.py:56` (the tests can call it too); or
     - in `test_experiments.py`, run the evaluation with the `handler` fixture from `test_tracing.py` (moved to `conftest.py`), and assert that `output["observation"]` is among the handler's chain names and that `output["session_id"]` is the root's `langfuse_session_id`.

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?** Unchanged: in the backend. The `max_concurrency` pin is a runtime setting, not a rule.
- **For each failure that must not spread, what happens when each call fails? Is there a test?** No new failure path. `stored_result` makes the same `api.get_application` call as before, inside `record_experiment`'s logged catch (`experiments.py:103-106`).
- **Is any logic, wording, limit or backend path written twice? Is error text matched?**
  - The observation name is written twice (Minor 1).
  - The pin is `len(tools.SCREENER_TOOLS)`, read from the tools list, not a new constant.
  - No error text is matched.
- **Do the agent's tools sit in one module?** Yes. `screener.py` only reads `tools.SCREENER_TOOLS`.
- **Are the agent's instructions a goal, inputs and a definition of done?** Not touched.
- **Does anything act on more than it owns?** No.

**Agent file Check lines that apply:**
- **The new recording-reference line:** every reference to the per-copy session is checked above. The one remaining risk is Minor 1.
- **The new inherited-config line:**
  - `max_concurrency` is now pinned.
  - `recursion_limit` is set by `config_for`.
  - `configurable` is reset by the `thread_id` (`_config.py:369-381`).
  - `callbacks` are inherited on purpose.
  - `metadata` and `tags` merge, as recorded in SWARM_TRACE's Declined to judge.
- **Signature change:** `stored_result` gained `run_id`. Its only caller is `upload` (`experiments.py:68`), and no doc, lab or script calls it.

## Earlier findings

- **SWARM_TRACE Important 1 (the experiment's dead per-copy session):** fixed, in code, test and docs. See Minor 1 for the one remaining duplicate.
- **SWARM_TRACE Minor 1 (the inherited `max_concurrency`):** fixed, with a test that fails without the pin.
- **Earlier SWARM reviews:** unchanged, as SWARM_TRACE recorded.

## Declined to judge

- **The new test asserts the config `config_for` returns, not the cap the `ToolNode` runs with.** That the explicit value beats the inherited one is library behaviour, verified above (`_config.py:386-422`). A test inside a tool reading `get_config()["max_concurrency"]` would also cover a future LangGraph that merges differently, but I don't count the current test as passing for the wrong reason.
- **The cap ties to the number of distinct tools (6), not to how many calls a turn can make.** Repeated `read_sections` can exceed it. As argued above the effect is a few milliseconds, so I didn't treat it as a defect.
- **The trace is `Evaluation N=<n>` but the experiment is `Swarm N=<n>`:** this is unchanged and a naming choice the plan states, as before.
- **`npm run check` and the pin-removed run:** I rely on the caller's figures.

## Process gaps

There are no Critical or Important findings, so no new rule is required. Minor 1 falls under the PROCESS question on wording written twice and the new recording-reference Check line, both of which already exist. No addition is needed.

## Verdict

**Ready to proceed.** Both SWARM_TRACE findings are fixed. The experiment now points at the evaluation's session and the screen's observation, which do exist. No reference to the old per-copy session is left where it is wrong. Pinning `max_concurrency` makes a screen in a swarm behave like one alone, and changes a screen alone only by capping its parallel tool calls at 6 instead of the executor's default. One Minor remains: write the `screen <id>` name once (or test the two places against each other) so the experiment's link can't drift from the trace again. It can go in the next commit.

## What was done

- Minor 1: `tracing.screen_name(application_id)` is the one place the name is written; `tracing.traced` and `experiments.stored_result` both call it, so the experiment's link can't drift from the trace.
