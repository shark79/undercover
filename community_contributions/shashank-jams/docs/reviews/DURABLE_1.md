# Code review: DURABLE Phase 1, tracing in Langfuse and keeping tests off live services

## Scope and method

I read the diff (`/private/tmp/claude-501/s/867049544944/scratchpad/durable_1.diff`) and every file it touches in full: `agent/tracing.py`, `agent/screener.py`, `agent/models.py`, `agent/__main__.py`, `scripts/benchmark.py`, `conftest.py`, `agent/tests/test_tracing.py`, `agent/tests/test_cli.py` and `scripts/test_benchmark.py`. I also read `agent/main.py`, `agent/forced.py`, `agent/tests/stubs.py`, `backend/settings.py`, `pyproject.toml` and `.env.example`. The docs I read were `docs/PLAN_DURABLE.md` (all of it), `docs/DURABLE.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md`, `docs/TECH_STACK.md`, `docs/STATUS.md`, `docs/SPEC.md` (searched for tracing; it has none) and both plan reviews.

I checked the library behaviour in the installed source under `.venv/lib/python3.12/site-packages/`, in `langfuse/langchain/CallbackHandler.py`, `langfuse/_client/get_client.py`, `langfuse/_client/resource_manager.py` and `langchain_core/callbacks/manager.py`. I did not open `data/evals/` or `.env`.

## Strengths

- `agent/tracing.py` is small and reads the keys when it is called, not at import (rule 15). It returns an empty config unless both keys are set.
- `stream_screen` gets the same thread id that `start_screening` / `start_run_screening` record (`screener.py:144-154`). So the session is `<application>-<thread>`, as the plan says.
- The installed Langfuse handler reads both metadata keys:
  - `langfuse_session_id` and `langfuse_trace_name` are read at `CallbackHandler.py:478-491`.
  - They are applied on the root `on_chain_start` (`:569-580`).
  - The screener passes an explicit `callbacks` list. It therefore replaces the callback manager inherited from the queue agent's tool run, and each screen becomes a root trace with its own session.
- `.env` now loads only at the two entry points. `test_cli.py:9` stubs `load_dotenv`, so no test writes `.env` values into `os.environ`.
- The benchmark drops `DATABASE_URL` inside `benchmark()` (`benchmark.py:95`), where a test can reach it. `test_benchmark.py:96-105` would fail without that line.
- The session test checks against the thread id the backend recorded in its `start` step. So it would fail if the screener sent a different id. It is not just repeating the code.

## Critical

None.

## Important

**1. The tests for "tests reach no live service" pass whether or not the fixture works, so success criterion 5 is not shown.**

- **Where:** `agent/tests/test_tracing.py:81-83` (`test_the_default_model_cannot_reach_openrouter_in_a_test`), `:51-52` (`test_without_langfuse_keys_nothing_is_traced`), and `conftest.py:36-50`.
- **The defect:**
  - The plan's criterion is: "with `OPENROUTER_API_KEY` exported in the shell, a test that builds the default model fails instead of reaching OpenRouter" (`PLAN_DURABLE.md:164`).
  - The test never puts the key in the environment. `models.py` no longer loads `.env`, and the checks ran with `.env` moved away. So `OPENROUTER_API_KEY` was missing before `no_live_services` ran.
  - If you delete `no_live_services` or empty `LIVE`, both tests still pass. They only fail when the developer's own shell happens to export the keys, and that is the one case the fixture exists for.
  - This is the agent file's "passes for the wrong reason" check, applied to the guard that rule 14 requires.
- **Failure scenario:**
  - Someone later drops `OPENROUTER_API_KEY` from `LIVE`, or renames the fixture so it is no longer autouse. CI and the pre-commit hook stay green.
  - The student then exports the key in their shell, as the Week 2 labs suggest, and commits.
  - A test that forgets its stub `llm` now reaches OpenRouter, and pays for it. With the Langfuse keys exported, test traces go to Langfuse.
- **Fix:** have the test set the keys itself, before the autouse fixture runs. Pytest sets up fixtures of a wider scope first, so a module-scoped fixture works:
  ```python
  @pytest.fixture(scope="module")
  def exported():
      with pytest.MonkeyPatch.context() as mp:
          for name in LIVE:  # from conftest
              mp.setenv(name, "live-value")
          yield

  def test_exported_keys_never_reach_a_test(exported):
      assert tracing.traced(APP, "t0") == {}
      assert "DATABASE_URL" not in os.environ
      with pytest.raises(KeyError, match="OPENROUTER_API_KEY"):
          models.model()
  ```
  That test fails if the fixture is removed, if it stops being autouse, or if `LIVE` loses a name.

## Minor

1. **`Raising` raises only on the start events** (`test_tracing.py:33-41`). The criterion says "a callback that raises on every event" (`PLAN_DURABLE.md:162`). All events go through the same `handle_event` (`langchain_core/callbacks/manager.py:342-350`), so the result would be the same today. Still, adding `on_llm_end`, `on_chain_end`, `on_tool_end` and `on_chain_error` matches the criterion and covers a real Langfuse handler failing at the end of a run.
2. **Nothing tests that the CLI loads `.env`.** `test_cli.py:9` stubs `load_dotenv` but never checks that it was called. Delete `agent/__main__.py:13` and every test still passes, yet `uv run -m agent` would then fail at `models.py:33` with `KeyError: 'OPENROUTER_API_KEY'`. Fix: have the stub record its call, and assert `override=True` in one test.
3. **`.env.example` doesn't list the new variables.** It lists only the model variables. The agent now reads `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. Phase 2 adds `DATABASE_URL`, and Langfuse's host variable may be needed for a non-default region. This can go in with Phase 6's docs, but those docs don't list `.env.example` today.

## Review questions (`docs/PROCESS.md`, Reviewing)

- **Where is each business rule enforced?** This stage adds no business rule. Tracing is harness code (`agent/tracing.py`). Nothing was added to tools, prompts or the dashboard.
- **For each failure that must not spread, what happens when each call on its path fails, and is there a test?**
  - **A Langfuse callback raises:** LangChain logs it and carries on (`manager.py:342-350`). It re-raises only if `handler.raise_error` is set. Langfuse's handler never overrides it, so it keeps `BaseCallbackHandler`'s default of `False`. Test: `test_tracing.py:72-78`, which asserts the report and the stored screen.
  - **`CallbackHandler()` itself fails to construct:** it is built inside `stream_screen` (`screener.py:61`), which runs inside `try_screen`'s guard (`screener.py:81-87`). At worst, that one attempt fails and the run goes on.
  - **Sending the traces fails:** this happens on Langfuse's background exporter, flushed at exit (`resource_manager.py:283`). It is not on the screening path.
- **Is any logic, wording, limit or backend path written twice? Is error text matched?**
  - `KEYS` (`tracing.py:10`) and `LIVE` (`conftest.py:36`) are each written once.
  - The `backend` fixture in `test_tracing.py:13-16` is a third copy of the same three lines in `test_screener.py:20` and `test_run_queue.py:22`. That pattern already existed.
  - `thread_of` matches the backend's `start` step text (`backend/main.py:278`) with a regex. It is test-only, and it is not error text.
- **Do the agent's tools sit in one module, apart from the harness?** Yes. `agent/tools.py` is untouched, and `tracing.py` sits on the harness side (rule 11).
- **Are the agent's instructions a goal, inputs and a definition of done, with no backend rule restated?** Unchanged in this stage.
- **Does anything act on more than it owns?** No:
  - `benchmark()` changes only its own process's environment.
  - `load_dotenv` runs only in `agent/__main__.py:13` and `scripts/benchmark.py:113`.
  - The labs load `.env` themselves. `labs/week1day4.ipynb` and `labs/week2day1.ipynb` never use the backend database, so `DATABASE_URL` can't reach them through the product.

## Other checks from the agent file

- **`.env` gaining variables:** I checked every place that loads `.env`.
  - `agent/__main__.py` gets `DATABASE_URL` and the Langfuse keys. That is intended, since Phase 4's checkpointer will read the URL.
  - `scripts/benchmark.py` drops `DATABASE_URL` but keeps the Langfuse keys, so benchmark screens are now traced (see Declined).
  - `scripts/generate.py` and the two labs are unaffected.
  - The backend no longer gets `.env` by importing `agent.models`. Nothing in `backend/` imports `agent`.
- **Races:** in a queue run, each parallel `screen_application` builds its own `CallbackHandler`. Langfuse creates its single client under a lock (`get_client.py:106`), and each screen is its own root run. I found no shared mutable state.
- **New locks, guards or dispatches:** none in this stage.
- **Async:** none.

## Earlier findings

- **`DURABLE_PLAN.md` Important 6 (the benchmark on Supabase):** fixed in code (`benchmark.py:95`), with a test (`test_benchmark.py:96-105`).
- **`DURABLE_PLAN_2.md` Minor 9 (the fixture must also remove the model keys):** fixed (`conftest.py:36-43`). Its test is the one in Important 1.
- **`DURABLE_PLAN.md` Important 1-5 and 7, and all its Minors:** the plan was fixed, as `DURABLE_PLAN_2.md` confirmed. The code they govern belongs to Phases 2-5 and isn't built yet.
- **`DURABLE_PLAN_2.md` Important 1 and Minors 1-8, 10, 11:** fixed in the plan (`PLAN_DURABLE.md:43`, `:52`, `:55`, `:59`, `:84`, `:256`, `:263`, `:269`). The code belongs to Phases 3-5 and isn't built yet.

## Declined to judge

- **Phase 2 work already in the working tree:** `backend/settings.py` exists, `backend/db.py:239` reads `settings.database_url()`, and `sqlalchemy` is in `pyproject.toml`. None of it is in this diff, so I didn't review it.
- **Benchmark runs are now traced in Langfuse:** this happens whenever `.env` holds the keys, under the same trace names as product screens (`screen APP-5001`). Whether they should be is the student's call. The plan doesn't say either way.
- **The queue agent's own model calls aren't traced:** the plan limits tracing to the screener.
- **Exit delay when Langfuse can't be reached:** at exit, Langfuse's flush may wait for its export timeout. I didn't trace how long.
- **The Langfuse host and region variable:** this depends on `.env`, which I didn't read.
- **`load_dotenv(override=True)` overrides shell exports:** such as the `MODEL_NAME=... uv run -m scripts.benchmark` example in the benchmark's docstring. This already happened before the change, because `models.py` did the same at import.
- **The screener inherits the queue agent's `configurable`:** this also predates the change.

## Process gaps

- **Important 1:** the agent file's "Tests" check ("Would each test fail if the code it covers broke, or does it pass for the wrong reason?") catches this at review. Nothing catches it while the test is written. Merge into `docs/CODE_STANDARDS.md` rule 14: "A test of that fixture sets the keys itself first, at a wider scope, so it fails if the fixture goes, whatever the shell or `.env` holds."

## Verdict

**Not ready to tick yet, but the fix is small.** The implementation matches Phase 1 of the plan, and the library behaviour it relies on is confirmed in the installed source. One Important finding remains: the test for criterion 5 passes whether or not the fixture works. Fix it with the module-scoped `exported` fixture above, then tick Phase 1. Before committing, also add Phase 1's tracing and the new `.env` loading to `docs/STATUS.md` (PROCESS step 4). The Minors are a line or two each.

## What was done

- Important 1: `agent/tests/test_tracing.py` gained a module-scoped `exported` fixture that sets every live key before the autouse fixture runs, and `test_exported_keys_never_reach_a_test`. The second review (`DURABLE_1_FIX.md`) found it still used the fixture's own list; that is fixed there.
- Minor 1: `Raising` raises on the start, end and error events of chains, chat models and tools.
- Minor 2: the CLI tests record `load_dotenv`'s call and assert `override=True`.
- Minor 3: `.env.example` lists the Langfuse keys, `LANGFUSE_BASE_URL` and `DATABASE_URL`.
- Process gap: merged into `docs/CODE_STANDARDS.md` rule 14.
- `docs/STATUS.md` describes the tracing, where `.env` is loaded, and the fixture.
