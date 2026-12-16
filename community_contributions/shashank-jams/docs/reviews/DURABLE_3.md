# Code review: DURABLE Phase 3, the backend's durable rules and the dashboard

I read the diff and every file it touches in full: `backend/main.py`, `backend/db.py`, `backend/agent_service.py`, `backend/schemas.py`, `backend/settings.py`, `backend/tests/test_durable.py`, `test_screening.py`, `test_queue.py`, `conftest.py`, the changed test in `agent/tests/test_screener.py`, `ReleasePanel.tsx` and its test, `ApplicationPage.tsx` and its test, `StepsPanel.tsx` and its test, `types.ts`, `api.ts`, `test-data.ts`, `e2e/api.ts`, `e2e/sign-off.spec.ts`, `e2e/agent-stand-in.ts`, `playwright.config.ts` and `docs/STATUS.md`. I also read `agent/screener.py`'s settle path, `docs/PLAN_DURABLE.md` (all of it), `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and the earlier DURABLE reviews. I could not run anything, so the check results are the caller's. I did not open `data/evals/`.

**The code is correct.** It holds against the plan's table "Every reader and writer of the changed statuses":
- Every check-then-write runs inside `db.connection()`.
- The release is idempotent and writes its step once.
- The repeated-screen comparison works (see below).
- The months guard, `in_progress_in` and `finish_run` match the plan.
- The sign-off task runs only after the commit, and the sign-off stands if the agent can't be reached.

The findings are two documentation gaps and one test that can't fail when it should.

## Critical

None.

## Important

**1. A Supabase schema made in Phase 2 has no `applications.thread_id`, and STATUS only tells you how to reset SQLite** (`docs/STATUS.md:5`, `backend/db.py:64`, `:282`).
- **The defect:** `metadata.create_all` never alters a table that already exists. Phase 2's live check ran `npm run seed` on Supabase, so that schema exists without the new column. STATUS line 5 says only "A SQLite database made before durable phase 2 or 3 … reseed it with `uv run -m backend.seed`".
- **Failure scenario:** `npm run dev` on Supabase after this commit breaks every endpoint the dashboard and agent use:
  - `list_applications` (`main.py:207`) fails with "column thread_id does not exist", so the queue page shows an error.
  - `application()` reads `row["thread_id"]` from a `SELECT *` (`main.py:179`) and gets a KeyError, so every application page returns 500.
  - `begin` (`main.py:294`) can't write the column, so no screen can start.
- `uv run -m backend.seed` doesn't fix this, because without the env file it resets the SQLite file. This is the same kind of mistake as DURABLE_2 Important 1.
- **Fix:** make line 5 cover both stores: "A store made before durable phase 3 (2026-12-16), SQLite or Supabase, has no `applications.thread_id`: reseed it, with `npm run seed` for Supabase (with `npm run dev` stopped) or `uv run -m backend.seed` for SQLite."

**2. STATUS still describes rules and recoveries this stage removed** (`docs/STATUS.md:8`, `:16`, `:107`, `:109`, and the docstring at `agent/screener.py:141-142`).
- **Line 8** says "Release is refused until then, for a hold, and a second time." Line 9 and `main.py:484-485` now return the application on a second release. The file contradicts itself.
- **Line 16** says Ctrl-C finishes the run "and the backend fails that run's in-progress application". Now it fails only the unscreened ones (`main.py:627`, through `in_progress_in`).
- **Line 107** says "restarting the backend fails a stuck application", and **line 109** says an application whose settling fails twice stays in progress "until its run finishes or the backend restarts". `db.init()` (`db.py:273-283`) no longer fails anything.
- **Failure scenario:** someone kills a solo `uv run -m agent APP-5001` (or its settling fails twice). They restart the backend, as line 107 says, and nothing changes. `APP-5001` stays `in_progress`, and `uv run -m agent APP-5001` is refused because `start_screening` needs `waiting`. Until Phase 5, the only way out is a reseed, which wipes the whole queue, and STATUS doesn't say so.
- **What else Phase 3 leaves stuck, also missing from Known limits:**
  - A signed-off rejection.
  - An approve the old screener didn't release, such as the case `test_screener.py:258-272` now asserts.

  Both stay `in_progress` with no Release button. Nothing releases them until Phase 5: today's `run_queue` doesn't carry anything on. The step text "its next run picks this up" (`agent_service.py:27`) isn't true until then either.
- **Fix:**
  - Correct lines 8, 16, 107 and 109, and the screener docstring.
  - Add a Known limit: "Until durable phase 5, nothing carries on or releases work left in progress: a killed solo screen, an approve the screener didn't release, and a signed-off rejection stay in progress. Reseed to clear them."

**3. The test of the agent-service guard still passes if the fixture stops being autouse** (`backend/tests/test_durable.py:214-216`, `conftest.py:54-60`; breaks rule 14).
- **The rule:** rule 14 says "A test of that fixture sets the keys itself first, from its own list and never the fixture's, at a wider scope, so it fails if the fixture goes or drops a name."
- **The defect:** `test_no_test_reaches_a_running_agent_service(agent_calls)` asks for the fixture by name, so the fixture runs for this test whether it is autouse or not.
  - If `autouse=True` is dropped, this test still passes.
  - Every other sign-off test (`test_screening.py:58`, `:119`, `test_store.py:95`, and several in `test_durable.py`) then calls the real `send`. `RESUMESCREENER_AGENT` isn't set there, so the call goes to the default `127.0.0.1:8102`.
  - In Phase 3 that port is closed, so the tests stay green without anyone noticing. From Phase 5, `npm run dev` runs the agent service on 8102, and the pre-commit hook would ask it to resume `APP-5001` in the dev database. That is the exact hazard the plan's "No test reaches a running process" names.
- **The plan criterion this doesn't meet:** "the whole backend suite makes no outbound call (the recorder is empty in every test but the service's own)". This test checks only itself.
- **Fix:** follow the pattern in `agent/tests/test_tracing.py:29-33`:
  - A module-scoped fixture exports `RESUMESCREENER_AGENT=http://127.0.0.1:8102` first.
  - The test does not take `agent_calls`. It asserts `agent_service.send is not REAL_SEND` and `settings.agent_url() != "http://127.0.0.1:8102"`.

## Minor

1. **Two of the release's guards are hidden by its status check** (`main.py:487-492`).
   - A hold is always `decided`, so even without `screen.decision == "hold"`, `require_status(row, "in_progress")` refuses it with 409.
   - A rejection that needs a sign-off is `waiting_for_sign_off` until it is signed off, so `if screen.requires_sign_off and not signed` can't be reached through the API.
   - No test fails if either guard goes. The second one is the plan's own enforcement point for "released only after a sign-off" (plan table, first row).
   - **Fix:** one test that puts a `waiting_for_sign_off` rejection into `in_progress` with `db.write`, then asserts the release is refused with 409 and no `release` step is written.
2. **The vitest criterion "a `release` step shows" is ticked, but no test covers it.**
   - `StepsPanel.test.tsx` covers only `tool_call`, `tool_result`, `error` and `read`.
   - The Playwright regex `^Released (?!the )` (`sign-off.spec.ts:26`) deliberately skips the step.
   - tsc does make sure the label exists, through `Record<Step["kind"], string>`.
   - **Fix:** add a `step(1, "release", "Released the approve")` case that expects "Release", or untick the criterion.

## Review questions (docs/PROCESS.md, Reviewing)

- **Where is each business rule enforced?** In the backend, as the plan's table says:
  - A repeated or different screen: `submit_screen` (`main.py:415-421`).
  - The status after a screen: `main.py:442-445`.
  - The months guard: `calculate_months` (`main.py:386-392`).
  - Never failed once screened: `fail_screening` (`main.py:346-349`).
  - Release once, final only, and its step: `release_decision` (`main.py:484-500`).
  - The busy check: `in_progress_in` (`main.py:272-284`).
  - The dashboard repeats no rule: `ReleasePanel` only shows `released_at` and `sign_off`.
- **Failure paths and their tests:**
  - The agent can't be reached after a sign-off: caught at `agent_service.py:41-45` and tested against a closed port (`test_durable.py:170-182`). The test asserts the sign-off stands and the step is recorded.
  - A failure after the screen is accepted: `fail_screening` refuses with 409, and the screener reads the record (`screener.py:96-101`, tested at `test_screener.py:258-272`).
  - A screened application doesn't block its run: tested for an approve and a signed-off rejection, with a second application starting (`test_durable.py:113-125`).
- **Is anything written twice, or error text matched?**
  - The sign-off read is factored into `signed_off` and the recruiter name into `recruiter_name`. The removed Release button takes its `api.ts` function with it.
  - No error text is matched, apart from tests asserting on 409s.
- **Do the tools sit in one module, apart from the harness?** Unchanged this phase. `release_decision` stays in `agent/tools.py` until Phase 4, as the plan says.
- **Are the instructions a goal, inputs and done?** Unchanged this phase. Phase 4 edits `screen.md`.
- **Does anything act on more than it owns?**
  - `finish_run` fails only its own run's unscreened applications.
  - The sign-off only asks the agent's service. The service decides what to resume (Phase 5).
  - `db.init()` no longer touches work another process started.
  - What this removes as a cleanup, and what clears the stuck work meanwhile, is Important 2.

**Other checks from the agent file:**
- **Each guard and every other writer of the same rows:**
  - `fail_attempt` is reached through `fail_screening` (now guarded) and `finish_run` (unscreened only, through `in_progress_in`).
  - The months DELETE in `fail_attempt` can't reach a screened application, so a stored screen always keeps its count. That makes `stored is None` at `main.py:388` defensive only.
  - `submit_screen`'s idempotent branch runs before `require_status`, so a repeat on a decided or released application returns 200, as the plan intends.
  - `release_decision`'s early return comes before every check, so a repeat writes no step. The test at `test_durable.py:37-47` fails if a second step is written.
- **Dispatch on status:**
  - `release_decision` covers every status: released (return), unscreened or hold (409), waiting for sign-off (409 through `require_status`), in progress and final (release).
  - The dashboard covers released, signed-off-not-released and neither.
  - Polling (`ApplicationPage.tsx:58`) covers `in_progress`, so the release shows with no reload.
- **The repeated-screen comparison:** `Screen` has no `extra="forbid"`, so `Screen(**recorded.model_dump())` drops `score` and `requires_sign_off`.
  - Pydantic v2's `__eq__` compares the type and field values, not `fields_set`. The stored record is a JSON round trip of `body.model_dump()`, and no field is normalised. So an identical screen compares equal, and any changed field doesn't.
  - Both branches are tested (`test_durable.py:83-91`, `test_screening.py:113-115`).
- **The months idempotency:** the same roles return the stored count, and other roles get 409 with the count unchanged. The 409 branch fails if the guard goes. The same-roles branch would also pass by recounting, which is harmless.
- **`in_progress_in`:** `screens.application_id` is a non-null primary key, so `NOT IN (SELECT …)` has no NULL trap, on SQLite or Postgres.
- **The sign-off's background task:** it is added after the `with db.connection()` block, so it runs after the commit and after the response.
  - `test_durable.py:185-199` reads the application from inside `send`. If the call ran before the commit, the SQLite reader would see no sign-off and the test would fail with a TypeError.
  - The send happens exactly once (`test_durable.py:65-80`, `agent_calls == [APP]`).
- **Can any test reach a live agent service?** Not today:
  - The autouse fixture swaps in a recorder and points `RESUMESCREENER_AGENT` at port 9.
  - The two tests that use the real `send` target port 9, or patch `httpx.post`.
  - Playwright's backend points at the stand-in on 8112.
  - The guard's own test is weak (Important 3).
- **An existing database:** Important 1.
- **`.env` gains a variable:** no. `RESUMESCREENER_AGENT` has a default and is read only through `settings.agent_url()`, when it is used (rule 15).

## Earlier findings

- **DURABLE_PLAN:** tracked in DURABLE_PLAN_2. All closed, or moved to later phases there.
- **DURABLE_PLAN_2:**
  - Important 1: the Phase 3 part is fixed. `finish_run` still fails unscreened in-progress applications (`main.py:627`), and `test_durable.py:147-156` tests it. The `carry_on` part is Phase 5.
  - Minor 1 (two `release` steps): fixed. The backend writes the step only when it releases (`main.py:500`).
  - Minor 6 (`run_id`): fixed. It is on `Application` and `ApplicationSummary`, with `thread_id` (`schemas.py:138-139`, `:151-152`), tested at `test_durable.py:159-167`.
  - Minor 9 (model keys in the fixture): fixed in Phase 1.
  - Minor 11 (name the agent tests Phase 3 changes): fixed. The plan names them at line 213, and `test_screener.py:270` changed.
  - Minors 2-5, 7, 8 and 10: these belong to Phases 4-6.
- **DURABLE_1, DURABLE_1_FIX, DURABLE_1_FIX_2:** all closed, per DURABLE_1_FIX_2.
- **DURABLE_2:** all fixed, per DURABLE_2_FIX. Its Important 1 (the missing-column warning for an existing store) comes back for Supabase in Important 1 above.
- **DURABLE_2_FIX:**
  - Minor 1: fixed (`db.py:291`, `DROP SCHEMA IF EXISTS`).
  - Minor 2: fixed (`db.py:224`, `.mappings().one()`).
  - Minor 3: fixed (`test_store.py:91`, `:95`).

## Declined to judge

- **Whether the caller's Supabase schema was already reseeded after this change:** it isn't visible from the code. STATUS still has to say it (Important 1).
- **`node e2e/agent-stand-in.ts` on Windows:** the plan said `.mjs`, and PROCESS asks for `.mjs` in `package.json` scripts. This is a Playwright web server, `e2e/reset-db.ts` already runs the same way, and `.nvmrc` pins Node 26, which strips types. I didn't count it as a defect.
- **The dashboard's wording:** "Signed off by REC-01 Avery Chen, <time>. The agent releases it next." against the plan's "at …; the agent releases it next." That is a matter of taste.
- **The old `create_agent` screener against this backend with a live model:** no stub-model test covers a rejection that needs a sign-off, where the screener tries `release_decision` and is refused. The behaviour is the same as before this phase.
- **`recruiter_name`'s bare `next()`:** it raises only if `recruiters.json` loses a recruiter who has already signed off. That is a data change, not a code path.

## Process gaps

- **Important 1:** the agent file's Check line ("does an existing database (the dev SQLite file, a live Supabase schema) still work, or do `docs/STATUS.md` and its reseed command say how to reset it?") covers it at review time. This is the second miss of the same kind, so it should be caught while building too. Add to PROCESS "Implementing", step 4: "When a phase adds or changes a table's columns, say in `docs/STATUS.md` how to reset each store that already exists, SQLite and Supabase, with its command."
- **Important 2:** PROCESS "Improving" step 4 covers only fixes ("When a fix changes how a rule behaves"), and the Planning bullet on removed cleanups covers only the plan. Change step 4 to: "When a phase or a fix changes how a rule or a recovery behaves, update every line in `docs/` and every docstring that states it, in the same change: search for the old wording. When a phase removes a cleanup that a later phase replaces, say in Known limits what stays stuck meanwhile and how to clear it."
- **Important 3:** rule 14 covers it, but its wording still lets a test request the fixture by name and so pass for the wrong reason. Add to the end of rule 14: "and never requests that fixture by name, so it fails if the fixture stops being autouse."

## Verdict

**Not ready to tick Phase 3 yet, but the fixes are small.** The backend rules, the locking, the idempotency, the sign-off task and the dashboard are correct, and they match the plan. Before ticking and committing:
- Fix Important 1 and Important 2: both are STATUS edits, plus one docstring.
- Fix Important 3: one test, rewritten to rule 14's pattern.
- The two Minors are a test each.

Then run the review agent again on the fixes.

## What was done

- Important 1: `docs/STATUS.md` says a store made before phase 3, SQLite or Supabase, needs a reseed, with each command. Supabase was reseeded with `npm run seed`, so its schema has `applications.thread_id`.
- Important 2: STATUS's lines on the release, Ctrl-C, the model timeout and failed settling now match the code, and the screener's docstring too. A Known limit says what stays in progress until phase 5 and that a reseed clears it.
- Important 3: `test_no_test_reaches_a_running_agent_service` no longer takes `agent_calls`. A module-scoped fixture points `RESUMESCREENER_AGENT` at the dev service first, and the test asserts that `send` is the recorder and the address isn't the dev service's. With the fixture's `autouse` removed, the test fails; restored, it passes.
- Minor 1: a test puts a rejection that needs a sign-off into `in_progress` with no sign-off, and asserts the release is refused with 409 and writes no step.
- Minor 2: `StepsPanel.test.tsx` shows a `release` step as "Release".
- Process gaps: PROCESS "Implementing" step 4 and "Improving" step 4 reworded as proposed; rule 14 gains "and never requests that fixture by name".
- `npm run check` with `.env` moved away: ruff, pyright 0 errors, pytest 190 at 99%, vitest 44, Playwright 9.
