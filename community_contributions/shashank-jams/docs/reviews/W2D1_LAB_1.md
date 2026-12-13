# Code review: the Week 2 Day 1 lab mirror, before the paid run

The code review agent's summary, saved word for word. Stage: `labs/week2day1_months.py`, `labs/week2day1.ipynb` and the GPT-6 Luna default. Reviewed against the working tree on 2026-12-12.

# Review: Week 2 Day 1 lab mirror (months tool, notebook) and the GPT-6 Luna default

Reviewed against `data/evals/harder/DATA_SPEC.md` sections 4 to 7, `data/screening_rubric.md` section 3, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` "Reviewing", the student's request, and Ed's `labs/week2day1.ipynb`. I read the diff and every file it touches, plus `data/evals/harder/` (`DATA_SPEC.md`, `decisions.json`, parts of `applications.json` and `candidates.json`). I also read the installed Langfuse and LangGraph sources to check how they behave when a task fails. Nothing else in `data/evals/` was opened, and nothing was run or written.

## Checked and correct

**The months rules match the answer key.** I fed `count_months` the right roles by hand for seven cases, and every result matches the key's `months` and per-role `calculation`:
- **APP-5201:** K1 67, K2 20. The part-time Velquist role inside Tarnwell adds 0 to K1 but 6 to K2, because K2's overlaps are taken within the K2 roles only, as the key does.
- **APP-5204:** K1 75.5. On the shortest reading, "2019 - 2023" is Dec 2019 to Jan 2023 (38 months) and "2017 - 2018" is 2 months. The result is pass, and `months` is the shortest count, as in the key.
- **APP-5213:** K1 68 (both overlapping pairs add 5), K2 16.
- **APP-5214:** K1 32 (the freelance role adds 0, the internships 1.5 each), K2 22.
- **APP-5220:** K1 77.5, K2 18.
- **APP-5222:** K2 is 2 on the shortest reading and 23 on the longest, because the end is capped at Nov 2026. The result is unclear, `months` is None, and K1 is 91.5.
- **APP-5223:** K1 95.5, K2 59.

The general rules also hold:
- The unclear rule (pass if shortest ≥ threshold, fail if longest < threshold, otherwise unclear) is right.
- Because the weighted union only grows as roles get longer, taking every years-only date at its shortest (or longest) reading at once gives the true minimum (or maximum).
- Only three years-only dates appear in the whole set (lines 457 and 2811 of `applications.json`), and none starts and ends in the same year.

**The A/B is set up fairly in structure.** Both arms use the same `luna` object, the same `INSTRUCTIONS`, rubric and job description, and the same `record_screen`. The only differences are `calculate_months` and `MONTHS_TOOL_LINE`. The system prompts differ by that one line and nothing else.

**The scoring is right:**
- `mistake_cost` matches the agreed matrix: a screener reject on an approve or hold costs 2,000, an approve on a reject or hold 150, and a hold on an approve or reject 40.
- `months_right` is False with no screen, requires both values to be None when the key's is None, and allows ±1 otherwise.
- `kappa` is standard Cohen's kappa. It gives 0.00 for approve-everything.
- Precision and recall use approve as the positive class.
- Straight-through is "not hold".
- `check()` returns False or None for a None screen, so a screen that finished with nothing recorded is a hold and is never "right".

**There is no race (see Minor 1 for why).** `recorded` is keyed by application id, and one application is screened once per run. It is cleared between runs, which are sequential because `run_experiment` blocks. Each screen gets a new `CallbackHandler`, created inside the item's OTel span. Each `run_experiment` gets a timestamped run name (`client.py:3246-3254`), so the two runs stay separate in Langfuse.

**`ROOT` and `sys.path`:** `ROOT = Path("..")` assumes the kernel's working directory is the notebook's folder. That is the VS Code and Jupyter default, and Ed's lab assumes the same (`Path("../data/evals/harder")`). Putting `ROOT` and `ROOT/scripts` first means this project's `backend` and `evaluate` win over any same-named package, including the repo root's `backend/` and HuggingFace `evaluate`. Re-running the cell only adds duplicate entries, which does no harm. I don't count it as a finding.

**Model change:** `agent/models.py`, `docs/STATUS.md:17` and `docs/TECH_STACK.md:9` agree. No other code reads the old default.

## Critical

None.

## Important

**1. A screen that raises an exception drops out of the run instead of counting as a hold, and the months tool adds a new way to raise one in its arm only.**
- **Where:**
  - `labs/week2day1_months.py:73-82`: `month_of` calls `int()` or `split("-")` on whatever the model sends.
  - `labs/week2day1.ipynb` cell [32], `screen_with`: nothing guards `agent.invoke`.
- **How it fails:**
  - Dates like `"Present"`, `"2024-02-01"` or `"Feb 2024"` raise `ValueError`. `start` and `end` (lines 32-38) are plain `str` with no pattern, so the input check doesn't catch them.
  - LangGraph's `ToolNode` returns only `ToolInvocationError` (argument validation) to the model and re-raises everything else (`langgraph/prebuilt/tool_node.py:383-391`). So `agent.invoke` raises.
  - Langfuse then logs the error and drops the item: `asyncio.gather(..., return_exceptions=True)` and the `isinstance(result, Exception)` filter (`langfuse/_client/client.py:2852-2860`).
  - The same happens in either arm when a model call fails after its 5 retries.
- **Failure scenario:**
  - In one months-tool run, the model writes `"Present"` for APP-5214's current role. The screen crashes, and APP-5214 is missing from `experiment.item_results`, `score_table` and `run_scores`.
  - That run is scored on 24 applications. A likely wrongful approve ($150) never shows in `cost_of_mistakes`, and accuracy, kappa, precision and recall use a different denominator from the baseline's.
  - The notebook's claim that a missing screen counts as a hold (cell [23] docstring, cell [29]) is false for this path, and the only sign is a logger line and a row count in cell [44].
- **Fix (two small changes):**
  - (a) Give `Role.start` and `Role.end` a pattern, for example `Field(pattern=r"^(\d{4}(-(0[1-9]|1[0-2]))?|present)$", ...)`. A bad date then becomes a `ValidationError`, which `ToolNode` wraps as `ToolInvocationError` (`tool_node.py:959-964`) and returns to the model to retry.
  - (b) In `screen_with`, catch an exception from `agent.invoke`, print it, and return `{"screen": recorded.get(id), "cost": 0}`. A crashed screen is then scored as a hold, as the notebook says, and every run has 25 rows.
  - Add one test: `count_months` rejects `"Present"` through `Role.model_validate`.

**2. `months_accuracy` compares the two arms on a counting convention that only the tool arm is given, and DATA_SPEC section 7 says not to score months that way yet.**
- **Where:**
  - Cell [23] `months_right` (±1 against the key's inclusive counts).
  - Cell [15] `INSTRUCTIONS` ("as section 3 of the rubric says").
  - `labs/week2day1_months.py:3-4`: the docstring credits "count each role from its start month to its end month, both included" to rubric section 3, which doesn't say it (`screening_rubric.md:29`).
- **Defect:**
  - The months tool counts inclusively. The baseline is told only to follow the rubric, which leaves the convention open.
  - DATA_SPEC section 7: "Until then, score months only on the knock-out labels." Cell [22] notes the open question but scores months the inclusive way anyway.
- **Failure scenario:**
  - The baseline reads "Jul 2021 - Sep 2022" as 14 months (subtraction), as models often do. It is then 1 short per role.
  - On APP-5201's six K1 roles that is about 5 months, so `months_right` is False, although the knock-outs, the decision and `right` are all correct.
  - The comparison table in cell [47] then shows a large `months_accuracy` gain for the tool. That gain comes from the convention, not from counting better.
  - `right`, the confusion matrix and the cost of mistakes are not affected, because DATA_SPEC rule 1 keeps every label on the same side of the threshold either way.
- **Fix:** this is the student's call. Either:
  - (a) Add DATA_SPEC section 7's one line to rubric section 3. Both arms then read it, and the docstring becomes true. This is the simplest option, since the tool already encodes it.
  - (b) Until the rubric says it, score months as section 7 says: whether the K1 and K2 labels match.

## Minor

1. **`MAX_CONCURRENCY = 5` does nothing, and cell [29] says otherwise.**
   - Langfuse's `_run_task` calls a sync task directly inside its event loop (`langfuse/experiment.py:1024-1032`). Each `agent.invoke` blocks the loop, so the 25 screens run one after another.
   - Each run takes about 5 times longer than cell [29] says ("5 at a time... a few minutes"). The serial running is also why nothing is racy.
   - **Fix:** use `MAX_CONCURRENCY = 1` like Ed and correct the text. Or make the tasks `async` with `await agent.ainvoke(...)`, which stays race-free because `recorded` writes distinct keys.
2. **On the shortest reading, a years-only date in the same year as the role's other end counts 0 months instead of at least 1** (`labs/week2day1_months.py:80-82`).
   - Examples: "2025 - 2025" reads as Dec 2025 to Jan 2025; "Jun 2025 - 2025" ends in Jan 2025; "2026 - present" starts in Dec 2026, after the November 2026 application date.
   - `months_of` then returns an empty list. No case in this set has this, but the tool is meant to follow the rubric generally.
   - **Fix:** clamp the shortest years-only start to `min((year, 12), end)` and the shortest years-only end to `max((year, 1), start)`.
3. **K2 counts only roles marked `engineering`** (`labs/week2day1_months.py:121-122`).
   - Rubric K2 is "12+ months whose role bullets show AI or ML shipped to real users", and DATA_SPEC section 6 says the tool takes "whether each counts for K1 or K2". Those are separate flags.
   - A shipped-ML role the model marks non-engineering, such as a data scientist, would be left out of K2. In this set every K2 role is also a K1 role in the key, so no label flips.
   - **Fix:** `"K2": [r for r in roles if r.ai_shipped]`.
4. **No test covers the "highest weight wins on an overlap" rule** (`labs/week2day1_months.py:104`).
   - The only overlap test pairs `full_time` with `contract`, both weight 1.0. Change `weight > best[month][0]` to first-listed-wins, and all six tests still pass.
   - APP-5201, 5202, 5215 and 5220 all have a part-time role inside a full-time one, and a model listing roles in resume order may put the part-time role first.
   - **Fix:** add a test with a `part_time` role listed before an overlapping `full_time` role, and assert it adds 0 to K1.
5. **Stale test name:** `agent/tests/test_models.py:21` is still `test_the_default_model_is_flash_at_low_effort`, but it now asserts GPT-6 Luna at medium.
6. **`record_screen` writes `{c: r["rating"] for c, r in ...}` again** (cell [17]) though `backend.scoring.ratings_of` already does it (`backend/scoring.py:25-27`), and the cell already imports from that module. CODE_STANDARDS 10: "Write each piece of logic once. Before writing a helper, search for one." **Fix:** `score(ratings_of(record["ratings"]))`.

## Review questions

- **Where is each business rule enforced?**
  - The months rules are in `labs/week2day1_months.py`, a lab tool outside the product, written fresh as DATA_SPEC section 6 asks. They don't import `scripts/check.py`.
  - The score comes from `backend.scoring.score` (cell [17]). Nothing in the product changed besides the default model.
  - The inclusive convention is the one rule written down only in code and not in the rubric (Important 2).
- **For each failure that must not spread, what happens on each call, and is there a test?**
  - The product's paths are untouched.
  - In the lab, a tool `ValueError` or an exhausted model retry drops the item from the run (Important 1). There is no guard or test for it.
- **Is anything written twice? Is error text matched as a string?**
  - `ratings_of` is reimplemented (Minor 6).
  - `THRESHOLDS` 36 and 12 repeat the rubric's numbers, as Ed's payout module repeats the policy's.
  - No error text is matched.
- **Do the agent's tools sit in one module, apart from the harness?**
  - The product's tools are unchanged.
  - In the lab, the rules are in their own module and the two tools are notebook cells, as in Ed's lab.
- **Are the instructions a goal, inputs and a definition of done, with no backend rule restated?**
  - The lab's `INSTRUCTIONS` restate rubric section 2's decision rules, as Ed's lab restates his.
  - The product's `backend/instructions/screen.md` is untouched.
- **Does anything act on more than it owns?**
  - The clean-up cell deletes every trace in the Langfuse project. It is opt-in (`CLEAN_UP = False`) and warned, as in Ed's lab.
  - Dataset items are updated in place by application id.
- **Docs:** `docs/STATUS.md:17` and `:78` and `docs/TECH_STACK.md:9` match the code.

## Earlier findings

The earlier reviews are of the harness build. Of what `HARNESS_FIX_3.md` left open:
- **Minor 1:** fixed. `api.Refused(500, ...)` is used at `agent/tests/test_run_queue.py:331` and `agent/tests/test_screener.py:325`.
- **Minor 2:** fixed. Rule 4 now reads "as one idempotent call that no optional write can skip", and rule 9 reads "may keep their own client" (`docs/CODE_STANDARDS.md:6,11`).

## Declined to judge

- **GPT-6 Luna's price in cell [1]:** I can't check it offline.
- **Whether GPT-6 Luna lists `structured_outputs` on OpenRouter**, which decides whether screens are forced or checked: I can't check it offline.
- **`docs/HARNESS.md:23` still says DeepSeek V4.1 Flash should be the default:** the student asked for the change directly, and STATUS records it. Whether to annotate the old brief is the student's call.
- **The notebook builds its own `ChatOpenAI` instead of calling `agent.models.model()`:** this mirrors Ed. `model()` follows `MODEL_NAME`, so reusing it could quietly run a different model.
- **The lab is a second reader of `data/evals/`, though rule 9 names `scripts/evaluate.py` as the one reader:** DATA_SPEC sections 5 and 6 and the student's request have the lab load `harder/`.
- **Decision accuracy and kappa count a finished screen with nothing recorded as a correct hold on the 6 hold cases, while `right` does not:** this is by design and mirrors Ed's "refer" default.
- **Edge values in the run scores:** `precision` is NaN when a run approves nothing, and `average_scores` then skips it through pandas' `skipna`. Unlikely, and not a scoring error on real runs.
- **Cell [40] uses an illustrative 2024-01 to 2024-10 role** that differs from APP-5214's real resume (Jan to Jul 2024 plus two internships). It doesn't claim to be the real case.
- **Tests and checks:** I ran nothing. I took the caller's results as reported.

## Process gaps

- **Important 1:** the PROCESS question about failures on a path is written for the product. Nothing covers an eval harness. New "Check" line for `.claude/agents/code-review-agent.md`: "In an eval or lab, check what the framework does when a task raises: does every item that errors still get scored the way the product would leave it (e.g. a hold), and does a new tool add a way to raise that only one arm of an A/B has?"
- **Important 2:** no rule or question covers it. New "Check" line for `.claude/agents/code-review-agent.md`: "In an A/B, is every rule or convention the scorer checks given to both arms in the same words, and does each metric scored follow the brief's own conditions for scoring it?"

## Verdict

Not ready for the paid run. Both Important findings are cheap to fix, and either would mislead the paid run's comparison:
- **Important 1:** a dropped screen silently changes one arm's denominator and cost of mistakes. The fix is a date pattern on `Role` plus a guard in `screen_with`.
- **Important 2:** `months_accuracy` would credit the tool for a convention the baseline was never told. The student needs to decide: add the line to the rubric, or score months on the K1 and K2 labels only.

The months rules themselves match the answer key on every case I worked by hand. The A/B is set up correctly, the scoring matches the agreed matrix, and nothing is racy. The Minor findings can go in with the fixes.

## What was done

- Important 1: (a) `Role.start` and `Role.end` have a date pattern, tested with "Feb 2024" to "Present"; (b) `screen_with` catches a failed screen and scores it as a hold.
- Important 2: waiting on the student's decision (the rubric line, or scoring months on the labels).
- Minor 1: the tasks are `async` with `await agent.ainvoke(...)`, so `MAX_CONCURRENCY = 5` takes effect; the text says so.
- Minor 2: a years-only date's shortest reading is clamped so a role never ends before it starts; tested with "2025" to "2025" (1 month shortest, 12 longest).
- Minor 3: K2 counts every role with AI shipped, engineering or not; tested.
- Minor 4: tested: a part-time role listed before an overlapping full-time role adds 0.
- Minor 5: renamed to `test_the_default_model_is_luna_at_medium_effort`.
- Minor 6: `record_screen` uses `ratings_of`.
- Process gaps: both Check lines added to `.claude/agents/code-review-agent.md`.
