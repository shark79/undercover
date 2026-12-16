## Code review: DURABLE Phase 3 fixes (after docs/reviews/DURABLE_3.md)

Phase 3 can be ticked and committed. All three Important findings, both Minors and all three process gaps from DURABLE_3 are fixed. What's left is two small wording gaps.

I read the full diff (`/private/tmp/claude-501/s/867049544944/scratchpad/durable_3_fix.diff`), DURABLE_3 including "What was done", `docs/STATUS.md`, `docs/PROCESS.md`, `docs/CODE_STANDARDS.md`, `backend/tests/test_durable.py`, `conftest.py`, `agent/screener.py` (lines 80-159), `StepsPanel.test.tsx` and `StepsPanel.tsx`. I also checked `agent/tools.py` `standing` and searched the product code for wording this phase made stale. I ran nothing, so the check results are yours. I did not open `data/evals/`.

## Critical

None.

## Important

None.

## Minor

1. **One docstring and one STATUS line still describe the old reason for the settle 409** (`agent/screener.py:93-94`, `docs/STATUS.md:17`).
   - The `fail_if_in_progress` docstring says the backend refuses "an application that is no longer in progress, such as one the screener decided". STATUS line 17 says "fail the attempt if still in progress; the backend refuses with 409 otherwise".
   - Since this phase, a screened approve the screener didn't release is still `in_progress`. Its 409 comes from the new screened guard (`main.py:346-349`), not the status check.
   - The behaviour is correct, since both cases are 409 and the record is read. But PROCESS "Improving" step 4, added in this same fix round, asks for every docstring that states a changed rule to be updated.
   - **Fix:** "refuses (409) to fail one that is no longer in progress or is already screened". Change STATUS line 17 the same way.

2. **STATUS line 20 doesn't mention the agent-service fixture.** It lists only `DATABASE_URL`, the Langfuse keys and the model keys as what the autouse fixtures remove. `conftest.py:54-60` now also swaps `agent_service.send` for a recorder and points `RESUMESCREENER_AGENT` at port 9.
   - **Fix:** add "and the agent's service (`agent_calls`)".

## Earlier findings (DURABLE_3)

- **Important 1 (no reset steps for an existing store): fixed.** STATUS line 5 covers SQLite and Supabase, each with its command, and the Commands section (line 94) matches. You say Supabase was reseeded; I can't check that from the code.
- **Important 2 (stale rules and recoveries): fixed.**
  - STATUS lines 8, 9, 16, 105, 107 and 109 now match the code.
  - The `screen_application` docstring (`screener.py:141-142`) is corrected.
  - Line 110 adds the Known limit for what stays in progress until phase 5, and says to reseed.
  - The leftover is Minor 1.
- **Important 3 (the guard test passed for the wrong reason): fixed.**
  - `test_no_test_reaches_a_running_agent_service` no longer asks for `agent_calls`.
  - `dev_service_exported` is module-scoped, so pytest sets it up before the function-scoped autouse fixture.
  - The test checks both stubs: `send is not REAL_SEND`, and the URL isn't the dev service.
  - `REAL_SEND` is captured when the module is imported at collection, before any fixture runs, so it really is the real function.
  - This meets rule 14 as reworded, and it agrees with your mutation check.
  - One side effect, harmless: the module-scoped env var stays set for the one test after it in the module, which the autouse fixture overrides.
- **Minor 1 (hidden sign-off guard): fixed.**
  - `test_a_rejection_that_needs_a_sign_off_is_never_released_without_one` forces `in_progress` with no sign-off. It asserts 409, no `release` step and `released_at` still empty.
  - It would fail if the `requires_sign_off and not signed` guard (`main.py:489-490`) went.
  - The `decision == "hold"` half (`main.py:487`) still can't be reached: every hold is `decided`. DURABLE_3's fix didn't ask for that one, so it is not counted here.
- **Minor 2 (no test for the release step): fixed.** `StepsPanel.test.tsx:52-57` asserts "Release,". That is the label plus its comma (`StepsPanel.tsx:25`), so the detail text "Released the approve" can't satisfy it.
- **Process gaps: all three applied.**
  - PROCESS "Implementing" step 4 (line 31).
  - PROCESS "Improving" step 4 (line 56).
  - Rule 14's new ending (`CODE_STANDARDS.md:16`).
- **Earlier DURABLE reviews:** unchanged from DURABLE_3's account. All are closed, apart from the items planned for phases 4 to 6.

## Review questions (docs/PROCESS.md)

None of the answers in DURABLE_3 changed: the fixes added tests and edited docs, and touched no product logic.
- **Business rules:** enforced in the backend (`main.py:346-349`, `:386-392`, `:415-421`, `:442-445`, `:484-500`).
- **Failure paths:** each has a test (`test_durable.py`, `test_screener.py:258-272`).
- **Written twice, or error text matched:** nothing written twice, and no error text matched outside test assertions.
- **Tools and instructions:** unchanged this phase.
- **Acting on more than it owns:** nothing does (`finish_run` goes through `in_progress_in`, and `db.init()` touches nothing).

## Declined to judge

- **Whether Supabase now has `applications.thread_id`:** it isn't visible from the code. You say you reseeded it.
- **`ApplicationPage.test.tsx:135` asserting there's no "Release decision" button:** it now passes trivially. It is harmless, and `ReleasePanel.test.tsx` covers it properly.
- **`node e2e/agent-stand-in.ts` on Windows:** same reasoning as DURABLE_3.

## Process gaps

None: there are no Critical or Important findings. Minor 1 is the kind of miss PROCESS "Improving" step 4 now covers.

## Verdict

**Ready to tick Phase 3 and commit.** The two Minors are one-line wording fixes, so do them before committing. They don't need another review round.

## What was done

- Minor 1: the `fail_if_in_progress` docstring and STATUS say the backend refuses with 409 one that is no longer in progress or is already screened.
- Minor 2: STATUS names the agent-service fixture (`agent_calls`).
