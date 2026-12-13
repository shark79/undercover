# Code review: fixes for W2D1_LAB_1, before the paid run

The code review agent's summary, saved word for word. Stage: the fixes for `docs/reviews/W2D1_LAB_1.md`, with rubric version 2026.4. Reviewed against the working tree on 2026-12-13.

# Review: fixes for W2D1_LAB_1 (the Week 2 Day 1 lab, before the paid run)

**Verdict: not ready for the paid run yet.** Both earlier Important findings and all six Minors are fixed, and the months rules still match the answer key. But the async change adds one new Important finding: the `luna` model is reused across several event loops, so screens in runs 2 to 4 can fail and be scored as holds. The fix is one line.

I reviewed against `docs/reviews/W2D1_LAB_1.md` ("What was done"), DATA_SPEC section 7, `data/screening_rubric.md` section 3, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` "Reviewing", `docs/SPEC.md` and `docs/TECH_STACK.md`. I read the diff, `labs/week2day1_months.py`, its test, the notebook cells, `backend/scoring.py`, `backend/instructions/screen.md` and `pyproject.toml`. I also read the installed sources for Langfuse (`_client/client.py`, `experiment.py`, `_client/utils.py`, `langchain/CallbackHandler.py`), LangGraph's `ToolNode`, langchain_openai's client setup, the openai SDK's retry code, and httpcore's connection pool. In `data/evals/` I opened only `harder/` (DATA_SPEC, `decisions.json`, and a search of `applications.json`). I ran nothing and wrote nothing.

## Checked and correct

**The date pattern (Important 1a) works, and a bad date goes back to the model as a retryable error.**
- `Role.start` (`labs/week2day1_months.py:33`) only accepts `YYYY` or `YYYY-MM` with month 01 to 12. `Role.end` (`:37`) also accepts lowercase `present`.
- `calculate_months` declares `roles: list[Role]`, so LangChain checks the input before the function runs. A bad date raises a pydantic `ValidationError` from that check.
- LangGraph turns that into a `ToolInvocationError` in the async path (`tool_node.py:1141-1153`) and in the sync path (`:981-991`).
- `create_agent` builds its `ToolNode` with the default error handler (`langchain/agents/factory.py:1144`). That handler returns the error text to the model (`tool_node.py:405-413`). So the model gets a tool error and can try again. The run does not crash.

**The guard in `screen_with` (Important 1b) works.**
- Any `Exception` from `ainvoke` is printed, and `messages = []`.
- `recorded.get(id)` still picks up a screen that was recorded before the failure.
- Langfuse therefore never gets an exception from the task, so it never drops the item (`client.py:2916-2924`). Every run has 25 rows, and a failed screen is scored as a hold.

**`max_concurrency=5` now takes effect.**
- `_run_task` awaits a coroutine task (`langfuse/experiment.py:1059-1067`).
- Items run through `asyncio.gather` under `asyncio.Semaphore(max_concurrency)` (`client.py:2896-2916`).

**Running screens at the same time mixes nothing up.**
- Each item's span is opened with `start_as_current_observation` inside its own asyncio task. Each task has its own copy of the context, so spans stay apart.
- `CallbackHandler()` is created inside each task, and it keeps its state per instance (`self._runs`). So traces stay apart.
- `recorded` gets one key per application, and an application is screened once per run.
- `run_experiment` blocks until its run ends (`run_async_safely` joins its thread). So `recorded.clear()` between runs is safe.

**The sync tools work under `ainvoke`.** LangChain runs a tool that has only a sync function in an executor thread. `calculate_months` does pure calculation. `record_screen` writes a different key for each application.

**The answer key's months are unchanged.**
- The new clamp in `months_of` (`:93` and the next line) only applies when a date is a year without a month. When the start year is before the end year, the `min` and `max` change nothing.
- I re-checked the three year-only dates in the set (`applications.json` lines 457 and 2811):
  - APP-5204: "2019 – 2023" gives Dec 2019 to Jan 2023, 38 months. "2017 – 2018" gives 2 months.
  - APP-5222: "2025 – 2026" gives 2 months on the shortest reading and 23 on the longest (the longest stops at Nov 2026), so K2 is unclear. K1 is 2 + 47 + 31 + 10 + 1.5 = 91.5.
- K2 now counts every role with `ai_shipped` (`:129`). The old K2 roles are a subset of the new ones, and the two are the same whenever every AI role is also an engineering role. That is true in the key for all seven cases.
- Re-derived from `decisions.json`:
  - APP-5201: K1 = 14 + 0 + 30 + 6 + 15 + 2 = 67; K2 = 14 + 6 = 20.
  - APP-5220: K1 77.5; K2 = 6 + 12 = 18.
  - APP-5223: K1 = 33 + 26 + 35 + 1.5 = 95.5; K2 = 59.
  - APP-5213 and APP-5214 use only month dates, so neither change can touch them (K1 68 / K2 16, and K1 32).

**Important 2, option (a), is done.**
- The new sentence in rubric section 3 (`data/screening_rubric.md:29`) matches DATA_SPEC section 7 word for word.
- Both agents' system prompts include `rubric` (cells [18] and [42]), so both arms read the rule in the same words. The module docstring and cell [22] are now true.
- With the rule now in the rubric, DATA_SPEC section 7's condition for scoring months is met.

**The rubric change breaks nothing in the product.**
- No section heading changed, so `backend/documents.py` still finds `rubric-1` to `rubric-8`. The Contents list in `backend/instructions/screen.md:28-37` and `backend/tests/test_sections.py` still match.
- No test or doc depends on the version string "2026.3".
- The product's agent reads `rubric-3`, so it now sees the counting rule too. That only settles a point the rubric left open. The backend does not check months.

**The Minor fixes have real tests.**
- The overlap-order test (`test_on_an_overlap_the_higher_weight_wins_whatever_the_order`) fails if first-listed-wins is used: it would give 30, not 36.
- The same-year test (1 month shortest, 12 longest) and the K2 non-engineering test both cover the new code.
- `record_screen` uses `ratings_of` (cell [17]).
- The test was renamed (`agent/tests/test_models.py:21`).

## Critical

None.

## Important

**1. One `luna` model is used across four event loops. Screens in runs 2 to 4 can fail with `RuntimeError: Event loop is closed` and be scored as holds.**
- **Where:**
  - Cell [18] builds `luna` once, and both agents use it (cells [18] and [42]).
  - Cell [32]: `await agent.ainvoke(...)`.
  - Cell [32] `run_experiment` calls `langfuse.run_experiment` four times in all.
- **Why it happens:**
  - Jupyter already has a running event loop. So `run_async_safely` runs each experiment in a new thread with `asyncio.run` (`langfuse/_client/utils.py:102-104, 143-151`). Each run gets a new loop, which is closed when the run ends.
  - `ChatOpenAI` builds its async client once, when the model is created (`langchain_openai/chat_models/base.py:1578-1591`). That client keeps open connections in a pool between requests.
  - langchain_openai's own docstring describes this failure (`_client_utils.py:538-541`): "an async client's connections belong to the event loop that opened them, so sharing one would make a model fail when another model has used it from a different loop (`RuntimeError: Event loop is closed`)". Their fix stops different models sharing a client. It does not cover one model used from several loops, which is this case.
  - When run 2 starts, the connection pool closes or reuses connections from run 1. Closing one calls into run 1's closed loop, which raises `RuntimeError` (httpcore `connection_pool.py:285-291, 341-345`; `http11.py:254-258`).
  - The openai SDK retries only `httpx2.RequestError`, `ssl.SSLError` and `anyio.EndOfStream` (`openai/_httpx2.py:105-109`, used at `_base_client.py:1827`). A `RuntimeError` is not retried, so the 5 retries don't help.
  - The error comes out of `ainvoke`. The new guard catches it, and the screen is scored as a hold.
- **Failure scenario:**
  - Baseline run 1 is clean: it is the first use of the async client, since cell [20] used the sync client.
  - At the start of baseline run 2, at least one screen (up to about 5, one per pooled connection) prints "the screener failed: Event loop is closed" and becomes a hold. The same happens in months-tool runs 1 and 2.
  - Each such hold on an approve or reject case costs $40 and lowers accuracy, kappa and recall by about 4 points per screen. The months-tool arm takes this in both of its runs and the baseline in only one, so the comparison is biased against the tool.
  - The request may already have reached OpenRouter before the failure, so it is paid for and then thrown away.
  - The free dry run never ran two experiment runs back to back, so it could not show this.
- **Fix (one line in cell [32]):** run the sync path in a thread:
  `result = await asyncio.to_thread(agent.invoke, {"messages": [...]}, config={"callbacks": [CallbackHandler()]})`
  - The sync client is cached and works from any loop and thread.
  - `to_thread` copies the context, so the Langfuse span nesting still works.
  - The semaphore still allows 5 screens at once.
  - Add `import asyncio` to cell [2]. Cell [29]'s text stays true.
  - Another option: build `luna` and the two agents inside each run. That is a bigger change.

## Minor

1. **The refusal test can't tell which pattern refused** (`labs/test_week2day1_months.py:88-90`).
   - `role("Feb 2024", "Present")` makes both fields invalid. If the `end` pattern were removed, the test would still pass because of `start`. The `end` field is exactly the "Present" case in the earlier scenario.
   - **Fix:** test each field alone, for example `role("2024-02", "Present")` and `role("Feb 2024", "present")`.
2. **`calculate_months`'s `application_date` is a plain `str`** (cell [38]; `labs/week2day1_months.py:126`).
   - A value like "2026-11" or "16 Nov 2026" raises `ValueError` in `split("-")`. LangGraph's default handler re-raises a `ValueError`, so the screen fails and is scored as a hold. This can only happen in the tool arm, which is the same kind of problem as the earlier Important 1.
   - The risk is low: the model copies `submitted_on`, and that is `YYYY-MM-DD` in all 25 applications.
   - **Fix:** `application_date: date` (pydantic parses it), or a pattern like on `Role`.

## Review questions

- **Where is each business rule enforced?**
  - The counting rule is now in rubric section 3 (`screening_rubric.md:29`), and `labs/week2day1_months.py` follows it. The script is a lab tool outside the product.
  - The score comes from `backend.scoring` (cell [17]).
  - The product changed only in the rubric text.
- **For each failure that must not spread, what happens when each call fails, and is there a test?**
  - In the lab, a bad date goes back to the model (tested only through `Role`, see Minor 1).
  - A raised screen is scored as a hold by the guard in `screen_with`. A notebook cell has no test.
  - The event-loop failure is new (Important 1).
  - The product's own paths are unchanged.
- **Is anything written twice? Is error text matched as a string?**
  - `ratings_of` is now reused.
  - The counting rule's wording is copied from DATA_SPEC into the rubric on purpose. The code docstring and cell [22] paraphrase the rubric.
  - No error text is matched.
- **Do the agent's tools sit in one module, apart from the harness?** The product's tools are unchanged. In the lab, the rules are in `labs/week2day1_months.py` and the tools are notebook cells, as in Ed's lab.
- **Are the instructions a goal, inputs and a definition of done, with no backend rule restated?** The lab's `INSTRUCTIONS` are unchanged (they restate the decision rules, as Ed's do). `backend/instructions/screen.md` is untouched.
- **Does anything act on more than it owns?** No change. Clean-up is still opt-in.
- **Docs:** No command changed. `docs/STATUS.md` and `docs/TECH_STACK.md:9` still match the default model.

## Earlier findings

**`docs/reviews/W2D1_LAB_1.md`:**
- **Important 1: fixed.**
  - (a) The patterns are at `:33` and `:37`. A bad date reaches the model as a `ToolInvocationError`.
  - (b) The guard is in `screen_with`.
  - The requested test was added, but it is weak (Minor 1).
- **Important 2: fixed, option (a).** The rubric is at version 2026.4, its sentence matches DATA_SPEC section 7 word for word, and both arms' prompts include it.
- **Minor 1: fixed, but the fix caused the new Important 1.** The async tasks make concurrency real.
- **Minor 2: fixed.** The same-year clamp is in place and tested. No key value changed.
- **Minor 3: fixed.** K2 now uses `ai_shipped` only, and it is tested.
- **Minor 4: fixed.** The test fails if first-listed-wins is used.
- **Minor 5: fixed.**
- **Minor 6: fixed.**
- **Process gaps:** both Check lines are in `.claude/agents/code-review-agent.md` (diff lines 9-10).

**`HARNESS_FIX_3.md`:** Minors 1 and 2 were already fixed, as the last review recorded. Nothing has changed them since.

## Declined to judge

- **The same-year clamp can overcount by up to 1 month in a rare case.** It pins the shortest reading of a role like "2025 – 2025" to January, but the true minimum might put that month inside another role. No case in the set has this, and it can only matter right at a threshold.
- **The order of Langfuse's propagated-attribute context in `CallbackHandler`.** Sync handlers run in a copied context under `ainvoke`. This could at most log OTel detach warnings. I can't confirm the effect without running it. The Important 1 fix (sync `invoke` in a thread) avoids it anyway.
- **Two `record_screen` calls in one model turn.** They could both pass the "already recorded" check, since tools run in parallel threads. That was true before this stage too, and the stage didn't change it.
- **Whether the rubric sentence changes any pilot eval label.** I may not open the pilot answer key. DATA_SPEC rule 1 covers only `harder/`.
- **`llm_cost` is 0 for a failed screen**, though its model calls cost money. This was the suggested fix and only affects reporting.
- **GPT-6 Luna's price and whether OpenRouter lists `structured_outputs` for it.** I can't check either offline (same as last time).
- **Tests and checks:** I ran nothing and took the caller's results as reported.

## Process gaps

**Important 1:** no rule or Check line covers how long async clients live across event loops, and the dry run only tested cells that cost nothing. Two new lines:
- "Check" line for `.claude/agents/code-review-agent.md`: "In async code that runs more than once (each `run_experiment`, `asyncio.run` or notebook call can start a new event loop), is any async client, model or connection pool built outside the loop and reused in the next one? Build it inside the run, or call the sync path in a thread."
- Step for `docs/PROCESS.md` "Rules": "Before a paid eval run, do one small run of the full path (every experiment and every run, back to back, with `TINY` on) and confirm no item failed."

## Verdict

**Not ready for the paid run.** All the earlier findings are fixed:
- The date pattern and the `screen_with` guard work, and every failed screen is now scored as a hold.
- The rubric's counting rule reaches both arms in the same words.
- The months rules still give the key's months on all seven cases.
- Nothing in the product breaks.

The async change, though, reuses `luna` across four event loops. Some screens in baseline run 2 and both months-tool runs will then fail with "Event loop is closed" and be scored as holds. That would bias the comparison against the months tool, which is what the paid run is meant to measure.

To unblock:
1. Make the one-line `asyncio.to_thread(agent.invoke, ...)` change in `screen_with`.
2. Do one run with `TINY = True` and `N_TIMES = 2` (5 applications × 4 runs, a few cents) and check that no "the screener failed" lines appear.
3. Then go ahead.

The two Minors can go in with that fix.

## What was done

- Important 1: `screen_with` runs `agent.invoke` in a thread with `asyncio.to_thread`, so no async client outlives its event loop; `import asyncio` added.
- Minor 1: two tests, one for each field's pattern.
- Minor 2: `calculate_months` takes `application_date: date`, so pydantic refuses a bad date and the model can retry.
- Process gaps: the Check line in `.claude/agents/code-review-agent.md`, and the tiny full-path run before a paid eval in `docs/PROCESS.md` "Rules".
- The tiny run (5 applications, both experiments, 2 runs each): see `docs/STATUS.md`.
