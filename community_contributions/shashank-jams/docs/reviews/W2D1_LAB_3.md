# Code review: fixes for W2D1_LAB_2, and the paid run's results

The code review agent's summary, saved word for word. Stage: the fixes for `docs/reviews/W2D1_LAB_2.md` and the outputs of the full paid run in `labs/week2day1.ipynb`. Reviewed on 2026-12-13.

# Review: fixes for W2D1_LAB_2 and the paid run's results (Week 2 Day 1 lab)

The code review agent's summary. Stage: the fixes listed in `docs/reviews/W2D1_LAB_2.md` "What was done", and the outputs of the full paid run saved in `labs/week2day1.ipynb`. I reviewed against the diff (`/private/tmp/claude-501/s/867049544944/scratchpad/w2d1-final.diff`), `labs/week2day1_months.py`, `docs/PROCESS.md`, `docs/CODE_STANDARDS.md`, `docs/STATUS.md` (Week 2 Day 1 section), `data/screening_rubric.md` section 3, `docs/reviews/W2D1_LAB_2.md`, and, in `data/evals/`, only `harder/decisions.json` plus a search of `harder/applications.json` for two resumes. I ran nothing and wrote nothing.

**Verdict in one line:** the code is ready to commit. Before you report the results, fix the `docs/STATUS.md` write-up, because it claims three things the run doesn't support (Important 1).

## Checked and correct

**Important 1 from W2D1_LAB_2 is fixed.**
- Cell [32] `screen_with` now runs `await asyncio.to_thread(agent.invoke, ...)`. The sync OpenAI client isn't tied to an event loop, so one `luna` works across all four `run_experiment` loops.
- `to_thread` copies the context, so Langfuse spans still nest. Up to 5 screens still run at once under the semaphore.
- Each `CallbackHandler()` is still made per screen. `recorded` still gets one key per application, and the GIL makes each dict write atomic.
- The run backs this up. All four runs report "25 items". There is no "the screener failed" line anywhere in the 100 screens, including baseline run 2 and both months-tool runs, which are where the old code would have failed.

**The two Minors are fixed.**
- `test_a_start_in_another_format_is_refused` makes only `start` invalid (`"Feb 2024"`, `"present"`). `test_an_end_in_another_format_is_refused` makes only `end` invalid (`"2024-02"`, `"Present"`). Each test fails if its own pattern is removed.
- Cell [38]: `calculate_months(application_date: date, ...)`. Pydantic parses the string, and cell [40] invokes it with `"2026-11-10"` and gets the expected 32/10. A bad date now becomes a `ValidationError`, which goes back to the model as a tool error. It no longer raises a `ValueError` in the tool arm only.

**The process gaps were added.**
- The async Check line in `.claude/agents/code-review-agent.md` matches the wording that was asked for.
- The new PROCESS rule (`docs/PROCESS.md:61`) asks for a tiny full-path run before a paid eval. You did that run (5 applications × 2 experiments × 2 runs) before the paid run.

**The comparison table matches the per-run outputs.** I recomputed every average:
- Baseline: decision accuracy (0.96+0.88)/2 = 0.92. Accuracy (0.72+0.76)/2 = 0.74. Months accuracy (0.76+0.80)/2 = 0.78. Precision (1.000+0.857)/2 = 0.929. Kappa (0.936+0.801)/2 = 0.869. Cost of mistakes (40+340)/2 = 190. Straight-through 0.74. LLM cost (0.066+0.031)/2 = 0.048.
- Months tool: decision accuracy 0.98, accuracy 0.80, months accuracy 0.92, precision (0.929+1)/2 = 0.964, kappa (0.934+1)/2 = 0.967, cost of mistakes 75, LLM cost 0.037. All match.

**The per-run scores match the misses tables.**
- Baseline run 1: `right` is False on 7 rows (5201, 5205, 5206, 5207, 5208, 5209, 5225), so 18/25 = 0.72. Months are wrong on 6 rows (5204, 5208, 5209, 5215, 5222, 5225), so 0.76. The only decision miss is 5208, a hold that costs $40. The screener holds 7, so straight-through is 0.72.
- Baseline run 1 kappa: the screener's split is approve 12, reject 6, hold 7, and the recruiters' is 13, 6, 6. Chance agreement is 234/625 = 0.3744, so kappa = (0.96 − 0.3744)/0.6256 = 0.936.
- Baseline run 2: the decision misses are 5204 (hold, $40), 5219 (approve, $150) and 5220 (approve, $150), which gives $340 and 22/25 = 0.88. The screener approves 14, of which the recruiters approved 12, so precision is 0.857.
- Months tool run 1: `right` is False on 4 rows (5201, 5205, 5211, 5217), so 0.84. The only decision miss is 5217, approved ($150).
- Months tool run 2: `right` is False on 6 rows (5201, 5206, 5207, 5209, 5211, 5215), so 0.76. Every decision is right.
- STATUS's "4 decision misses in 50 cut to 1" and "11 months misses cut to 4" are both correct: 6+5 and 2+2.

## Critical

None.

## Important

**1. `docs/STATUS.md:28-37`: the write-up claims three things the run doesn't support.**

- **(a) "All 100 screens completed" is not quite true: 99 screens were recorded.**
  - Baseline run 1 ended APP-5225 with "Nothing recorded" and NaN months.
  - No exception was raised, since there's no "the screener failed" line. The agent's loop finished without a successful `record_screen` for that application.
  - Its `llm_cost` was $0.0330, about 25 times a normal screen (about $0.0013). That points to many turns or long reasoning, for example `record_screen` refused by validation again and again, or the screen recorded under a different `application_id`. The outputs don't say which. The Langfuse trace for that item will.
- **(b) "for less model cost" comes from that one runaway screen.**
  - APP-5225 alone is half of baseline run 1's $0.066.
  - Without it, run 1 is about $0.033–0.034. With run 2 at $0.031, the baseline costs about $0.032 a run, against the tool's $0.035–0.038.
  - The tool arm costs about 10% more a run, as you'd expect from the extra tool turn.
- **(c) The decision, kappa and cost-of-mistakes gains are credited to the months tool, but most of the baseline's decision misses are not counting misses.** Of the baseline's 4:
  - APP-5204, run 2: held for years-only dates, which is the key's `dates` trap. The tool fixes this: its shortest reading gives 38 months and a clear pass.
  - APP-5208, run 1: held. K1 was 93.5 against the key's 107.5, but K1 still passes at 93.5, so the count didn't cause the hold. Some other hold-reason judgement did.
  - APP-5219, run 2: approved. This is the reapplication trap (`history`). The months were right.
  - APP-5220, run 2: approved, though K2 was counted correctly at 18. The miss is the SQ4-vs-resume hold reason. Baseline run 1 held it correctly.
  - So 5219 and 5220 together are $300 of the baseline's $380 over both runs, and both are run-to-run judgement misses, not counting misses.
- **APP-5225 also flatters the baseline's scores.**
  - `decision_of(None)` returns "hold", and the recruiter's decision is hold. So decision accuracy, kappa, straight-through and the cost of mistakes all count that non-screen as a correct hold. Only `right` and `months_right` score it as a miss.
  - If it counted as a decision miss, baseline run 1 would score 0.92, not 0.96, and the baseline average would be 0.90, not 0.92.
  - This bias favours the baseline, so it doesn't overturn the direction of the result. But it needs saying.
- **Failure scenario:** someone reads STATUS and concludes the tool is cheaper and that it removed $115 a run of mistake cost by fixing the counting. Neither is what the run shows.
- **Fix:** reword STATUS. Suggested bullets:
  - "99 of 100 screens were recorded. In baseline run 1, APP-5225 ended without a screen after about 25 times the usual model cost. It is scored as a hold by convention, which matches the recruiter, so the baseline's run-1 decision scores are one decision too generous."
  - "Model cost: excluding that screen, the baseline costs about $0.032 a run and the tool about $0.037."
  - "The firm result is months accuracy: 11 misses to 4, and every K1 count right in the tool arm. Decision accuracy (4 misses to 1) and the cost of mistakes ($190 to $75) moved too, but only APP-5204 run 2 is a counting miss the tool fixed. APP-5219 and APP-5220 are judgement misses that also vary from run to run in the baseline. With 2 runs of 25, those gains are not clearly the tool's."

## Minor

1. **Cell [32] `screen_with`: a screen that ends without recording looks the same as a real hold in the log.**
   - When `screen` is None it prints `APP-5225: hold`. That's how the case got past the "confirm no item failed" check in the new PROCESS rule.
   - **Fix:** print `"{id}: no screen recorded"` when `screen is None`, and have the tiny-run check look for both lines.
2. **Rubric section 3 (`data/screening_rubric.md:29`) doesn't say how to weight a "part-time contract".**
   - The rubric says "part-time roles count half; contract ... count in full". APP-5215's "Machine Learning Engineer (part-time contract)" fits both, and the key counts it half.
   - The tool arm's `kind` Literal (`labs/week2day1_months.py:41-49`) makes the model pick one. In months-tool run 2 it chose a full-weight kind:
     - K2 = 14, which can only be the 14-month contract at weight 1.0 with the current role left out. In run 1, 7 is the same contract at half.
     - That made the K2 knock-out a pass (the rationale says "K2 passes"), so `right` is False. Only the reject decision kept it from being a $150 wrongful approve, and the outputs don't show why the screener still rejected.
   - **Fix:** settle it in the rubric, so both arms read the same words (the A/B Check line). For example: "a part-time contract counts half." Don't put it in the tool's `kind` description, which only one arm sees. This is a rule change, so ask the rubric's owner first.

## The misses, by cause (key `failure_class` and `trap` against the outputs)

**Months tool arm, 12 rows:**

| Application, run | Class | Cause |
|---|---|---|
| 5201 r1, r2 | counting | Months right, decision right. C1/C3 or the score band (key: C1 4, C3 4, 60-79). Not counting. |
| 5205 r1 | evidence | C1/C3 or band. Knock-outs must all pass for an approve, and the key passes them all. |
| 5206 r2 | scope | C1/C3 or band |
| 5207 r2 | fairness | C1/C3 or band |
| 5211 r1, r2 | history | C1/C3 or band (the withdrawal was handled: approved) |
| 5217 r1 | critical | C3 rated 3 or more against the key's 2, so approved ($150). This is the key's trap exactly. |
| 5209 r1 (months only), r2 (both) | history | K2 43 against 46 (classification, below). In r2, also C1/C3 or band. |
| 5215 r1 (months only), r2 (both) | counting | K2 7 and then 14, against 10 (classification, below). In r2 the K2 knock-out is also wrong. |

So 9 of the tool arm's 10 `right` misses are C1/C3 ratings or the score band. The 10th, 5215 run 2, is a K2 knock-out caused by role classification. STATUS's "the remaining misses are C1 and C3 ratings or the score band" should allow for that one. "Accuracy stays at 0.80" should say it rose from 0.74 to 0.80.

**Baseline arm:** these are counting misses that the tool arm never makes:
- 5204 (`dates`, both runs): K1 119.5 and 119 against 75.5. The years-only roles were read on their longest reading, +22 and +22. In run 2 this caused the trap hold.
- 5208 r1: K1 93.5 = 107.5 − 14, so the current AI role was left out of K1.
- 5216 r2: K1 70.5 = 76.5 − 6, the same pattern.
- 5215 r1: K1 94 = 95.5 − 1.5, so the internship was dropped.
- 5222 (`dates`, both runs): K1 84.5 and 89.5 against 91.5.

The baseline's other misses are judgement: C1/C3 or band on 5201, 5205, 5206, 5207 and 5209; the reapplication on 5219; the hold reasons on 5208 and 5220; and 5225, with no screen recorded.

**Are the tool arm's months misses caused by role classification? Yes, all 4.**
- **APP-5209 (both runs), K2 43 against 46.** The difference is exactly the 3-month "Forward Deployed Engineer | Crandell & Moor Consulting | Sep 2026 - Present" role, marked not `ai_shipped`. Its bullets say "scoping and building an exceptions agent". The baseline left it out too (43 in both runs), so this is the model's judgement, not the tool's arithmetic.
- **APP-5215, K2 7 (run 1) and 14 (run 2) against 10.**
  - Both runs leave out "AI Engineer | Brenthollow Insurance | Sep 2026 - Present" (`ai_shipped` false). Its bullets say "Building a claims summarization assistant ... for 300 adjusters".
  - Run 2 also gives the part-time contract a full-weight `kind` (Minor 2).
  - The baseline also got 7 in both runs.
- In both roles the bullets describe work in progress. The rubric's K2 test is "role bullets show AI or ML shipped to real users", so the model's reading is at least defensible. See Declined to judge.
- STATUS's third bullet is right, but it should add "and what kind each role is (5215 run 2)".

## Review questions

- **Where is each business rule enforced?**
  - The counting rule is in rubric section 3 and `labs/week2day1_months.py` (a lab tool, outside the product).
  - The score comes from `backend.scoring` (cell [17]). Nothing in the product changed this stage.
- **What happens when each call on the failure path fails, and is there a test?**
  - A raised screen is caught once in `screen_with` (cell [32]) and scored as a hold, as CODE_STANDARDS rule 4 asks for.
  - A screen that finishes without recording is also scored as a hold, but it isn't labelled (Minor 1).
  - Bad dates are refused by pydantic, and each pattern now has its own test. The notebook cells have no tests, as before.
- **Is anything written twice? Is error text matched as a string?** No new duplication, and no error text is matched.
- **Do the agent's tools sit in one module, apart from the harness?** The product's tools are unchanged. The lab's tools are notebook cells, as in Ed's lab.
- **Are the instructions a goal, inputs and a definition of done?** Unchanged this stage.
- **Does anything act on more than it owns?** No. Clean-up is still opt-in (`CLEAN_UP = False`).
- **Docs:** STATUS's commands match the code, but its results write-up overclaims (Important 1).

## Earlier findings

**`docs/reviews/W2D1_LAB_2.md`:**
- **Important 1: fixed** (`asyncio.to_thread(agent.invoke, ...)`). The four back-to-back runs show no failure.
- **Minor 1: fixed.** Each date field has its own refusal test.
- **Minor 2: fixed.** `application_date: date`.
- **Process gaps: both added.** The Check line is in the agent file, and the rule is at `docs/PROCESS.md:61`.

**`docs/reviews/W2D1_LAB_1.md`:** all findings were fixed, as W2D1_LAB_2 recorded. This stage didn't touch them.

## Declined to judge

- **Why APP-5225 ended without a screen, and why 5215 run 2 rejected while its rationale passes K2.** The truncated outputs can't show either. The Langfuse traces can.
- **Whether the key is right to count the two 3-month in-progress roles (5209 and 5215) for K2.** That's the data owner's call. Note it in the report, since all 4 of the tool arm's months misses come from it.
- **Statistical significance.** Two runs of 25 is too few to separate the tool from run-to-run variance on decision-level metrics. I said so in Important 1 instead of testing it.
- **GPT-6 Luna's price.** I can't check it offline. I took the reported costs as printed.
- **Tests and `npm run check`.** I ran nothing and took the caller's report.
- **The other modified files in the working tree** (`agent/models.py`, `agent/tests/test_models.py`, `docs/TECH_STACK.md`, `pyproject.toml`, `labs/results/*.json`). They're not in this stage's diff.

## Process gaps

**Important 1 (a results write-up that overclaims).** No rule or question covers reporting an eval. New Check line for `.claude/agents/code-review-agent.md`:
- "In an eval's write-up: recompute each reported total and check it is not driven by one outlier item; for each claimed gain, name the items behind it and whether the change under test caused them, and say when the runs are too few to separate the change from run-to-run variance."

Optional, for Minor 1: extend the PROCESS rule at `docs/PROCESS.md:61` to "...and confirm no item failed or ended without a result".

## Verdict

**Ready to commit, and ready to report once `docs/STATUS.md` is corrected.**
- The fix for W2D1_LAB_2's Important 1 works: 100 screens over four back-to-back runs with no screener failure.
- Both Minors and both process gaps are done.
- The comparison table matches the per-run outputs and the misses tables exactly.

The months tool's real, attributable win is the months:
- Months accuracy rose from 0.78 to 0.92.
- Every K1 count was right in the tool arm.
- The years-only trap (APP-5204) is gone.
- Its 4 remaining months misses all come from the model's role judgement (`ai_shipped`, plus `kind` once), not from arithmetic.

Before you report, reword STATUS (Important 1):
- 99 screens were recorded, not 100.
- The baseline is not more expensive once APP-5225's runaway screen is removed.
- Most of the decision and mistake-cost gains are judgement misses that vary from run to run, not counting fixes.

Minors 1 and 2 can go in with it, but Minor 2 changes the rubric, so ask its owner first.

## What was done

- Important 1: the STATUS write-up is reworded along the suggested lines: 99 of 100 screens recorded, the cost comparison without the runaway screen, and the gains split into what the tool caused (months, APP-5204) and run-to-run judgement misses.
- Minor 1: `screen_with` prints "no screen recorded" when nothing was recorded (in the notebook's source; the saved outputs are from the run before the change), and the PROCESS rule now asks to confirm no item failed or ended without a result.
- Minor 2: put to the student, who owns the rubric (how a part-time contract counts).
- Process gap: the eval write-up Check line is added to `.claude/agents/code-review-agent.md`.
