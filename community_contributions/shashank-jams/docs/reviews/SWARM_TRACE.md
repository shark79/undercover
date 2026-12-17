# Review: SWARM_TRACE, the swarm traced in Langfuse with each screen nested inside it

**Stage:** After Phase 5, at the student's request, the dispatcher's run became one Langfuse trace. `tracing.traced_run` names it `Swarm N=<n>` or `Evaluation N=<n>`. Its session is the run's id, and its tags are the run's id and kind. `finished_run` passes it to `dispatch(..., trace)`. The `work` node no longer uses a fresh `contextvars.Context()`. `traced()` names each screen `screen <id>`, and when `in_a_trace()` finds a Langfuse handler already in the parent's callbacks, the screen adds no handler of its own.

**Reviewed against:** `docs/PLAN_SWARM.md` (the changed lines), `docs/SWARM.md` (the brief, line 60 and line 78), `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` "Reviewing", the agent file's Check list, and earlier reviews `docs/reviews/SWARM_*.md`.

**How:**
- I loaded `superpowers:requesting-code-review` and followed its `code-reviewer.md` template.
- I read the diff (`/private/tmp/claude-501/s/867049544944/scratchpad/trace.diff`) and, in place, `agent/tracing.py`, `agent/dispatcher.py`, `agent/screener.py:1-110`, `agent/graph.py:30-210` and `agent/experiments.py`.
- I checked the library claims against the installed code in `community_contributions/shashank-jams/.venv` (Langfuse 5.2.0, LangGraph 1.2.24, langchain_core).
- `npm run check` (pytest 366, vitest 81, Playwright 15, exit 0) and the two mutation checks are the caller's results. I can't run them.

## Strengths

- **(a) Verified: Langfuse applies session, trace name and tags only at the root run.**
  - `CallbackHandler.on_chain_start` calls `_parse_langfuse_trace_attributes` and enters `propagate_attributes` only `if parent_run_id is None` (`langfuse/langchain/CallbackHandler.py:569-591`).
  - Below the root, `_get_langchain_observation_metadata` → `__join_tags_and_metadata` drops the `langfuse_*` keys with `_strip_langfuse_keys_from_dict(..., False)` (`:509-529`, `:1474-1490`, `:1842-1856`).
  - So a nested screen's `langfuse_session_id`, `langfuse_trace_name` and `langfuse_tags` are dropped, as the plan says.
- **(b) Verified: the inherited handler nests the screener's spans under the dispatcher's trace, even from a worker thread.**
  - The parent is found by run id (`_get_parent_observation`, `:666-680`), not by the thread's context.
  - The child is started with `otel_trace_api.use_span(self._otel_span)` on that parent (`langfuse/_client/span.py:1156-1159`).
  - Children pick up the root's session and tags through `_use_root_propagated_attributes` (`:1409-1459`), which merges the root's saved propagation context into the current thread's context.
- **(c) Verified: `in_a_trace()` finds the dispatcher's handler from inside `config_for`.**
  - `RunnableCallable.invoke` and `RunnableSeq.invoke` set `var_child_runnable_config` to `patch_config(config, callbacks=run_manager.get_child())` (`langgraph/_internal/_runnable.py:462,471,779-794`).
  - That is a `CallbackManager` whose `.handlers` are the parent's inheritable handlers, so the `isinstance(callbacks, BaseCallbackManager)` branch (`tracing.py:26-27`) reads them.
  - `test_a_dispatch_is_one_trace_with_every_screen_nested_once` proves it end to end. `(swarm,) = handler.made` would fail if any screen built a second handler, and the caller's mutation check confirms it does.
- **(d) Checkpoint namespace stays at the root, for a reason in the installed code.**
  - `ensure_config` drops the inherited `configurable` whenever the explicit config carries a `thread_id` (`langgraph/_internal/_config.py:360-381`).
  - So the screener gets neither the parent's `checkpoint_ns` nor its `__pregel_runner_submit`. That would otherwise have made it a subgraph, or put its tasks on the dispatcher's executor, which is capped at N.
- **(d) `recursion_limit` and the Meter are unaffected.**
  - `config_for` sets 60 explicitly, and `ensure_config` takes it over the inherited value (`:386-422`).
  - The Meter is merged into the `agent` node's own config (`graph.py:163-167`), so it still sees only that node's two calls.
- **`run_name` doesn't leak.** `patch_config` deletes `run_name` whenever it replaces callbacks (`_config.py:229-236`), so `Swarm N=<n>` names only the root and `screen <id>` names only the screener's root.
- **No lazy-singleton race.** `CallbackHandler()` (and Langfuse's `get_client`) for a swarm is now built once in `traced_run`, on the calling thread, before the fan-out. Before this change each branch built its own.
- **The tests can fail.**
  - Dropping `in_a_trace` makes `(swarm,) = handler.made` fail.
  - Restoring the fresh context makes `assert watcher.models > 0` and the `screen <id>` names in `test_dispatcher.py:496-498` fail.
  - The monkeypatch targets `tracing.CallbackHandler`, the importing module's name, as the Check list asks.

## Critical

None.

## Important

1. **`agent/experiments.py:51`: every evaluation's Langfuse experiment now records a session id that no longer exists.**
   - **Defect:**
     - `stored_result` returns `"session_id": f"{copy_id}-{application['thread_id']}"` as the link from each experiment item to the copy's screen. Langfuse 5.2.0 can't link a past trace to a dataset run, so this was the only link (`docs/PLAN_SWARM.md:359`).
     - Every evaluation goes through `run_evaluation` → `finished_run` → `tracing.traced_run(run, at_once)` (`dispatcher.py:167`). With the keys set, each copy's screen now runs nested in the `Evaluation N=<n>` trace.
     - In that trace its `langfuse_session_id` is stripped (`CallbackHandler.py:569`, `:1842-1856`), and its spans carry the evaluation's session, the run id.
     - Copies are never signed off and resumed: `forget_waiting_threads` clears their threads. So no copy ever gets a trace of its own, and the session `<copy id>-<thread id>` is never created.
   - **Failure scenario:** after an N=25 evaluation, someone opens an experiment item in Langfuse and follows its `session_id` to read why a copy was misjudged. The session doesn't exist. The screen is reachable only by opening the `Evaluation N=25` trace and finding `screen E…-APP-50xx` by hand.
   - **Tests and docs:**
     - `agent/tests/test_experiments.py:106` still asserts the old format. It passes because it checks a string formula, not anything in Langfuse.
     - `docs/STATUS.md:23` ("its Langfuse session id `<copy id>-<thread id>`") and `docs/PLAN_SWARM.md:359` now describe something that isn't so.
     - The trade-off this stage recorded in PLAN_SWARM ("the per-application session now applies only to screens outside a swarm") doesn't mention the experiment.
   - **Fix:**
     - Have `stored_result` return the evaluation's session (`run["run_id"]`, passed in from `upload`) and the screen's observation name (`f"screen {copy_id}"`), say `{"session_id": run_id, "observation": f"screen {copy_id}"}`.
     - Update `test_experiments.py:106` to match, and update `STATUS.md:23` and `PLAN_SWARM.md:359`.

## Minor

1. **`agent/screener.py:28-35` (`config_for`): a screen inside a swarm now inherits the dispatcher's `max_concurrency` (N), which caps its parallel tool calls. Nothing in the code or docs says so.**
   - **Defect:**
     - `patch_config` keeps `max_concurrency` in the work node's child config (`_config.py:228-245`).
     - `ensure_config` copies it into the screener's config, since `config_for` doesn't set it (`_config.py:351-358`).
     - `ToolNode` runs a turn's tool calls on `get_executor_for_config(config)` (`langgraph/prebuilt/tool_node.py:843`), and that is a `ContextThreadPoolExecutor(max_workers=config.get("max_concurrency"))` (`langchain_core/runnables/config.py:660-675`).
     - Under the fresh context, the screener ran its tool calls with no cap.
   - **Failure scenario:**
     - At N=1, a turn with four `read_sections` calls runs them one after another.
     - The same screen run alone (CLI) or at N=25 runs them together.
     - Phase 6 compares `seconds` per application across N = 1, 5 and 25. The N=1 arm now carries a small, unrecorded handicap. It is probably small, since the tools are local backend calls that already queue on the write lock.
   - **Fix:** either pin it in `config_for` (`config["max_concurrency"] = len(tools.SCREENER_TOOLS)`, so a screen behaves the same inside and outside a swarm), or record it in the `work_node` docstring and the dispatcher paragraph of `STATUS.md`. Setting it to `None` would not work: `ensure_config` skips empty values (`_config.py:356`, `:386`), so the inherited N would stay.

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?** Unchanged: in the backend. Tracing adds no rule.
- **For each failure that must not spread, what happens when each call fails? Is there a test?**
  - A raising callback is still swallowed by LangChain's `handle_event`. `test_a_callback_that_raises_does_not_stop_the_screen` still covers the screen.
  - The swarm-level handler is behind the same `handle_event`, so a Langfuse failure inside a dispatch doesn't stop a branch.
  - No new failure path was added.
- **Is any logic, wording, limit or backend path written twice? Is error text matched?**
  - `keys_set()` (`tracing.py:18-20`) is the one key check in `tracing`.
  - `experiments.record_experiment:96` keeps its own copy, `all(os.getenv(k) for k in KEYS)`. It could call `tracing.keys_set()`. That copy was already there before this stage, so I don't report it as a finding.
  - No error text is matched.
- **Do the agent's tools sit in one module?** Not touched.
- **Are the agent's instructions a goal, inputs and a definition of done?** Not touched.
- **Does anything act on more than it owns?** No. A screen outside a graph (CLI, a resume in the service's background thread, `scripts/benchmark.py`) finds no handler in the context and keeps its own trace and session.

**Agent file Check lines that apply:**
- **Signature change:** `dispatch` gained an optional `trace`. Every call (`dispatcher.py:167`, `test_dispatcher.py:205`) and the docs' `dispatch(run_id, at_once, llm)` still run.
- **Lazy resource:** see Strengths. The handler and client are now built before the fan-out.
- **Patched attribute:** the importing module's name is patched (`test_tracing.py:214`). Correct.
- **Rule 14:** `test_without_keys_a_run_is_named_but_not_traced` relies on the autouse fixture removing the keys. The tests that need keys request `keys` themselves.

## Earlier findings

- SWARM_PLAN through SWARM_5_FIX: every Critical, Important and Minor finding was recorded as fixed, the last one (SWARM_5_FIX Minor 1, the re-start give-up test) included.
- This stage reverses only SWARM_2's accepted design point (the fresh context, `dispatcher.py:299` then). PLAN_SWARM records the reversal as made at the student's request.

## Declined to judge

- **The brief's "tag each application's trace with its run's id" (`docs/SWARM.md:60`) and the success criterion "the applications of the N=25 dispatch are found together by its tag" (`:78`).**
  - Inside a swarm an application no longer has a trace of its own. The tag is on the swarm's trace, which holds every screen.
  - This is the student's explicit request, recorded in PLAN_SWARM. Whether it meets the customer's line 60 is the student's call.
- **One Langfuse handler shared by N worker threads.**
  - Its state is plain dicts and sets, changed one operation at a time (`_track_run`, `_attach_observation`, `_detach_observation`), which is atomic under the GIL.
  - The only iteration (`_reset`) runs when the root ends, after every branch.
  - The screener already shared one handler across its parallel tool threads. I found no race in the code, but it has not been exercised live at N=25.
- **The dispatcher's metadata (`langgraph_node`, `langgraph_checkpoint_ns`, the run's `langfuse_*` keys) now merges into the screener's config metadata** (`_config.py:402-408`). The screener's own keys win where both are set. I found nothing in the project that reads that metadata, and I didn't trace whether the checkpointer persists it.
- **The trace is named `Evaluation N=<n>` but the experiment for the same run is `Swarm N=<n>`** (`experiments.py:74`). This is a naming choice the plan states, not a defect.
- **A screen nested in a graph that has callbacks but no Langfuse handler, with the keys set, would start a trace with no session.** Its root run has a `parent_run_id` the new handler never saw. Only a direct `dispatch()` call with no `trace` reaches this, and only tests make that call. `run_dispatch` and `run_evaluation` always pass `traced_run`.
- **`npm run check` and the mutation checks:** I rely on the caller's figures.

## Process gaps

- **Important 1:** `docs/PROCESS.md` "Improving with every review" step 4 ("update every line in `docs/` and every docstring that states it ... search for the old wording") covers the two doc lines. It doesn't cover code that builds a reference to the old structure. Proposed Check line for `.claude/agents/code-review-agent.md`: "When a stage changes where or how something is recorded (a trace, a session, a tag, a name), grep every place that builds a reference to it (an id in an output, a link, an experiment item, a test, a doc), and check that each still points at something the new code creates."
- **Minor 1:** proposed Check line: "When a stage lets a nested graph or runnable inherit its parent's config, list every key it now inherits (`max_concurrency`, `recursion_limit`, `configurable`, `metadata`, `tags`, `callbacks`) and say what each changes inside the child."

## Verdict

**Not ready to proceed until Important 1 is fixed.** The tracing change itself is correct. I checked each library claim (a) to (d) against the installed Langfuse 5.2.0 and LangGraph 1.2.24 code, and the tests would fail if the inheritance or the `in_a_trace` guard broke. But every evaluation's experiment now links each item to a Langfuse session that is never created, and a test and two doc lines still describe the old link. Fix that, decide whether to pin or document the inherited `max_concurrency`, and run the review again on the fixes.

## What was done

- Important 1: `experiments.stored_result(copy_id, run_id, scores)` returns `"session_id": run_id` and `"observation"`, the screen's name in the evaluation's trace; `upload` passes the run's id; `test_experiments.py` asserts both; `docs/STATUS.md` and `docs/PLAN_SWARM.md` describe the new link and note the old per-copy session as changed.
- Minor 1: `screener.config_for` pins `max_concurrency` to `len(tools.SCREENER_TOOLS)`, so a screen in a swarm behaves as one alone. New test `test_a_screen_in_a_swarm_keeps_its_own_cap_on_parallel_tool_calls`, which fails with the pin removed (checked).
- Process: both proposed Check lines are added to `.claude/agents/code-review-agent.md`.
- The fixes were reviewed again in `docs/reviews/SWARM_TRACE_FIX.md`.
- On "Declined to judge" (the brief's per-application tag): inside a swarm the tag is on the swarm's trace, which holds every screen; this follows the student's explicit request.
