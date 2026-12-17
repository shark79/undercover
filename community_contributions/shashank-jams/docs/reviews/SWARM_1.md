# Review: SWARM_1, Phase 1 of docs/PLAN_SWARM.md

Stage: the default model (low effort, 3 retries), cost and time recorded by run (the Meter callback, the `model_calls` and `work` tables, `record_model_call` and `record_work`), the Langfuse run tag, and `agent/usage.py`'s retry counter. I reviewed it against `docs/PLAN_SWARM.md` (Phase 1 and the design sections it relies on), `docs/SWARM.md`, `docs/SPEC.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `docs/reviews/SWARM_PLAN.md`. I read the diff in full, then every changed file in place. I checked the library claims against the code installed in the project's `.venv`.

## Strengths

- Metering failed attempts works as designed. `agent/graph.py:165-171` puts the posts in a `finally`, so the first call's cost is still recorded when the node fails after it (test at `agent/tests/test_meter.py:73`).
- Each failure to record is caught where it happens and only logged, so the screen goes on: `post_calls` at `graph.py:64-72` and `span` at `screener.py:43-54`. A failure inside the Meter itself is also swallowed, by LangChain's `handle_event` (`langchain_core/callbacks/manager.py:342-350`, since `raise_error` is False).
- I checked three library claims against the installed code, and all three hold:
  - openai logs `Retrying request in %f seconds (retry %i of %s)` at INFO (`openai/_base_client.py:1272`).
  - Langfuse reads `langfuse_tags` from the metadata (`langfuse/langchain/CallbackHandler.py:494`).
  - The reply's `response_metadata` carries `token_usage` before `on_llm_end` fires (`langchain_core/language_models/chat_models.py:2110-2114`, `langchain_openai/chat_models/base.py:2185,2215`).
- An existing store keeps working: `metadata.create_all` in `db.init()` (`backend/db.py:307`) adds the two new tables, and `reseed()` drops them. `docs/STATUS.md` says this correctly.
- The backend refuses a body without `run_id` (422), and an unknown application or run (404), on both operations (`backend/tests/test_usage.py`).

## Critical

None.

## Important

None.

## Minor

1. **`docs/DEMO_DURABLE.md:26` and `docs/DEMO_DURABLE.md:83` still call `screener.config_for` with two arguments.**
   - Defect: this stage made `run_id` a required third argument (`agent/screener.py:25-27`).
   - Failure: `docs/STATUS.md` points to this file as the guide to trying the build by hand. A student following section 1 step 3, or section 4's `get_state_history` snippet, gets `TypeError: config_for() missing 1 required positional argument: 'run_id'`.
   - Fix: pass `app['run_id']` on line 26 and `None` on line 83.

2. **`agent/graph.py:53`: the Meter fails if a reply's usage is null.**
   - Defect: `message.response_metadata.get("token_usage", {})` returns `None` when the key is there with a null value. `langchain_openai` writes `"token_usage": response_dict.get("usage")` (`base.py:2185,2215`), so a server that leaves out `usage` gives exactly that.
   - Failure: on such a server (one reached through `MODEL_BASE_URL`), `used.get(...)` raises `AttributeError` inside the callback. LangChain logs "Error in Meter.on_llm_end callback" and the call is never recorded, so the run's cost and time come out low. The `started` entry is also left behind. OpenRouter always sends `usage`, so the default path is safe.
   - Fix: `used = message.response_metadata.get("token_usage") or {}`.

3. **The span on a failed invoke has no test, and neither does a run's span.**
   - Defect: the plan says "A span is recorded even when its invoke raises, so a failed attempt's time counts", and `screener.py:47-54` does that. But only three tests read the `work` table (`test_meter.py:68,119,123`), and none of them covers a failed invoke. No test checks either that a span records its run id inside a run; the agent-side tests only check `None`.
   - Failure: someone changes `span` to post only on success, or `run_graph` passes `None` in place of `run_id`, and every test still passes.
   - Fix: in `test_a_node_that_fails_after_a_call_still_records_the_call` (`test_meter.py:73`), also assert `(span,) = rows("work")`. In `test_every_model_call_is_recorded_with_its_cost_and_run`, assert `{w["run_id"] for w in rows("work")} == {run_id}`.

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?**
  - The stage adds no business rule.
  - The backend refuses negative tokens, cost or seconds (`backend/schemas.py:226-229`, `Field(ge=0)`), a missing `run_id` (`schemas.py:225,234`), and an unknown application or run (`backend/main.py:378-382`, `known`).
  - The default effort and the retry count are settings in `agent/models.py:12-14`, not rules.
  - Nothing deterministic sits only in a tool, a prompt or the dashboard.
- **For each failure that must not spread, what happens when each call on its path fails?**
  - A failed `record_model_call` is caught per call (`graph.py:66-72`). Tested at `test_meter.py:87`.
  - A failed `record_work` is caught in `span` (`screener.py:50-54`). Tested at `test_meter.py:102`.
  - A node that fails after a model call still posts that call (`graph.py:170-171`), and the original error goes on to `try_screen`. Tested at `test_meter.py:73`.
  - A Meter error is swallowed by LangChain (`manager.py:342`).
  - These tests screen an application alone, not inside a run with another item after it. Phase 1 has no dispatcher, and every catch sits below the run boundary, so a run behaves the same. Phase 2's failure-path tests should repeat these in a dispatch.
- **Is any logic, wording, limit or backend path written twice? Is error text matched as a string?**
  - Nothing is written twice.
  - `agent/usage.py:8,18` matches openai's log text, "Retrying request". That is a log line, not error text, and the plan chose it because no response reports retries (`PLAN_SWARM.md:21`). Only one module matches it.
  - The backend paths are built only in `agent/api.py:125-143`.
- **Do the agent's tools sit in one module, apart from the harness?**
  - Yes. `agent/tools.py` only gains `ScreenerContext.run_id`.
  - The Meter and the posts live in the harness (`agent/graph.py`), and the spans in `agent/screener.py`.
- **Are the agent's instructions a goal, inputs and a definition of done?**
  - The stage leaves them unchanged.
- **Does anything act on more than it owns?**
  - Nothing writes another process's work.
  - A carry-on attributes its cost, time and Langfuse tag to the run id on the application's record (`screener.py:181`, `screener.py:230`). So a later run's carry-on, or `uv run -m agent <id>` on an application left from a run, records under the first run. The plan lists this as a departure that Phase 2's `carry_on_in_run` fixes.

## Agent file Check lines that apply

- **Lazily built process-wide resources:** `usage._counter` is built at import. `Logger.addHandler` checks for and adds the handler under the logging lock, so two threads calling `install()` at once can't install it twice. `Counter.emit` runs under `Handler.handle`'s lock, so parallel retries can't lose a count. Each node builds its own Meter.
- **A table's new columns:** covered under Strengths. The two new tables are created at startup, and the docs say so.
- **`.env`:** no new variable.
- **Tests that make a backend call fail:** they raise `api.Refused(500, ...)`, the way `api.call` does.
- **`docs/STATUS.md` against the code:**
  - It matches on the model, the two tables, the operations, the tag and the counter.
  - It says the posts happen "after the node"; they happen in the node's `finally`, which has the same effect.
  - `docs/DEMO_DURABLE.md`, which it links to, does not match (Minor 1).

## Earlier findings (docs/reviews/SWARM_PLAN.md)

- **The retry counter would always read 0, since the logger sits at WARNING:** fixed. `usage.install()` sets INFO (`agent/usage.py:27`), with a test at `test_meter.py:129`.
- **A failed attempt's model cost:** fixed (`graph.py:165-171`, test `test_meter.py:73`).
- **`run_id` as a required, nullable input:** fixed (`schemas.py:225,234`, test `backend/tests/test_usage.py:42`).
- **Not due yet:** findings 1 to 6, and the minors on tiny and the forced/checked counts, belong to Phases 2 to 4.

## Declined to judge

- **`labs/week2day1.ipynb:742` still says Luna at medium is "the product's default model":** that notebook builds its own model at medium (`:850`) and is a record of a past lab.
- **`RecordWork` takes its timestamps as unchecked strings, with no check that a span starts before it finishes:** only the agent writes them, and nothing reads them until Phase 4.
- **Every record post takes the global write lock:** at N=25 that adds contention, but it belongs to Phase 2's wait design and lock measurement.
- **Spend recorded under the first run on a carry-on:** a stated plan departure, resolved in Phase 2.
- **The retry count is process-wide and includes sign-off resumes running at the same time:** already a Known limit in the plan.
- **Whether OpenRouter's live reply for GPT-6 Luna carries `usage.cost`:** the plan review confirmed it, and I did not repeat a live call.
- **`test_the_retry_counter_counts_the_openai_clients_retry_lines` leaves `openai._base_client` at INFO, with the counter attached, for the rest of the session:** harmless, since no test calls a model.
- **`MODEL_BASE_URL` with `MODEL_NAME` unset still sends `reasoning_effort="low"`:** this was already the case before the stage.
- **`npm run check`:** I can't run it. I rely on the orchestrator's figures in `PLAN_SWARM.md:147` (pytest 251 at 98.69% coverage, vitest 44, Playwright 9).

## Process gaps

There are no Critical or Important findings, so no rule needs to change. One optional Check line for `.claude/agents/code-review-agent.md`, for the class of mistake behind Minor 1:

- "When a stage changes a function's signature, grep `docs/`, `labs/` and `scripts/` for every call to it, including commands in hand-run guides, and check that each still runs."

## Verdict

Ready to proceed to Phase 2. The stage builds what Phase 1 plans, every success criterion is backed by a test or a confirmed library check, and none of the findings is Critical or Important. Fix Minor 1 before handing over, since it breaks the hand-run guide that `docs/STATUS.md` points to. Minors 2 and 3 are one-line changes that can go in the same commit.

## What was done

- Minor 1: `docs/DEMO_DURABLE.md` passes `app['run_id']` and `None` to `config_for`.
- Minor 2: `agent/graph.py` reads `token_usage` with `or {}`; a new test, `test_a_reply_whose_usage_is_null_records_zero`, fails without the fix and passes with it.
- Minor 3: the failed-node test asserts its span, and the run test asserts every span carries the run id.
- Process: the optional Check line is added to `.claude/agents/code-review-agent.md`, merged with no near-duplicate.
- The `.env`-moved check criterion was run by the orchestrator (pytest 251, vitest 44, Playwright 9, all green) and ticked.
