# Review: SWARM_3, Phase 3 of docs/PLAN_SWARM.md

**Stage:** starting a dispatch from the dashboard. It covers:
- the agent service's `POST /api/dispatches`, with a `threading.Lock` busy flag released in the dispatch thread's `finally`;
- the `resuming` set, which the dispatcher's `list` closure skips;
- the backend's `start_dispatch`, which relays 409 and answers 503 or 502;
- `StartDispatchForm`, and `RunPanel` as a table with cost and time;
- the e2e stand-in's `/down` and `/up`, and `dispatch.spec.ts`.

**Reviewed against:** `docs/PLAN_SWARM.md` (Phase 3, the design sections and the builder's departures), `docs/SWARM.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md`, and `docs/reviews/SWARM_PLAN.md`, `SWARM_1.md` and `SWARM_2.md`.

**How:** I read the whole diff, then these files in place: `agent/service.py`, `agent/dispatcher.py`, `backend/agent_service.py`, the sign-off and `start_dispatch` parts of `backend/main.py`, `backend/db.py` (engine and connection), `conftest.py`, `dashboard/src/api.ts`, `QueuePage.tsx`, `playwright.config.ts` and `e2e/harness.spec.ts`. I loaded `superpowers:requesting-code-review` and followed its reviewer template.

## Strengths

- **The busy lock is released on every path once the thread is running.**
  - `dispatch_and_log` (`agent/service.py:48-59`) releases in a `finally`, after an `except Exception` that logs.
  - A `threading.Lock` may be released by a thread other than the one that took it, so taking it on the request's threadpool worker and releasing it in the dispatch thread is valid.
  - A refused body (422) never reaches `acquire`, and a test checks that (`test_the_service_refuses_n_outside_1_to_25`).
- **SWARM_PLAN finding 4 is met without new code.** `run_dispatch` calls `stop_running_runs` on every accepted start (`dispatcher.py:164`), and `test_a_run_left_running_is_stopped_when_the_next_start_is_accepted` covers it.
- **Nothing is written before the service is called.**
  - `backend/agent_service.start_dispatch` (`:36-51`) only posts.
  - The service only takes the lock and starts a thread.
  - `test_a_start_with_the_service_down_answers_503_and_writes_nothing` compares the runs, applications and steps tables before and after.
- **The skip set is read when the list is made, not when the graph is built.** `list_work` is a closure over the live `resuming` set (`dispatcher.py:77-80`). `set.add`, `set.discard` and `in` are each atomic under the GIL, and nothing iterates the set.
- **Polling after a start ends.**
  - `startedAfter` holds the id that was latest before the start (`QueuePage.tsx:27-29, 62-64`).
  - It is cleared as soon as any different run id comes back.
  - A refused start never sets it, because `onStarted` runs only on success.
  - The vitest checks that polling stops once the new dispatch appears.
- **The e2e stand-in is Windows-safe and isolated.** `request.socket.destroy()` and `node:http` behave the same on Windows. `workers: 1` keeps `/down` from leaking into other specs, and the 503 spec restores `/up` in a `finally`. Nothing that `npm run dev` starts changed.

## Critical

None.

## Important

1. **`dashboard/src/components/StartDispatchForm.tsx:5-7, 18-28, 48-50`: the dashboard repeats the backend's limit, which breaks `docs/CODE_STANDARDS.md` rule 8.**
   - **Defect:**
     - Rule 8 says: "the dashboard never repeats a rule or a limit: it shows what the backend returns."
     - The form hard-codes `MIN_AT_ONCE = 1` and `MAX_AT_ONCE = 25`, refuses outside them before sending, writes them into the input's `min` and `max`, and writes them into the message.
     - The canonical limit is `backend/schemas.py:267` `MAX_AT_ONCE = 25`.
     - The project already has the pattern for this: `AttemptPanel` reads `max_attempts` from the backend rather than repeating it (`backend/main.py:183`). It was fixed that way after `HARNESS_FIX_2`.
   - **Failure scenario:**
     - The backend's limit changes, for example to 15 so a process stays within Supabase's connection budget.
     - The page still accepts 16 to 25.
     - The backend then answers 422, and `api.ts:23-27` turns that into "Request failed (422)", because FastAPI's validation detail is a list, not a string.
     - The page's own message still says "from 1 to 25".
     - Two sources of the same limit drift, which is exactly the class of bug rule 8 exists to stop.
   - **Judgment on the departure:**
     - The plan's criterion "The queue page refuses N outside 1 to 25 before sending" is the defect. `docs/SWARM.md` §3 asks only that a recruiter chooses N from 1 to 25. It does not ask the page to check N.
     - `docs/PROCESS.md` says "A design the plan prescribed is reviewed too: if the plan was wrong, say so and fix the plan", and "If a rule looks wrong, stop and ask".
     - Writing the breach into Known limits does not make it a decision; the student did not choose it.
   - **Fix:**
     - Rewrite the criterion as "the queue page shows the backend's refusal of N outside 1 to 25".
     - Drop the client check and the hard-coded `min`/`max`.
     - Make the backend's refusal readable:
       - either the backend serves the limit, as `max_attempts` is served, and the form uses it for the input's bounds;
       - or `main.start_dispatch` (or a narrow validation handler) answers 422 with a string detail built from `MAX_AT_ONCE`.
     - Update the vitest and the e2e "refuses N outside 1 to 25" spec to assert the backend's message, not the page's.

## Minor

1. **`agent/service.py:65-67`: if the thread fails to start, the busy lock stays held for good.**
   - **Defect:** `running.acquire()` succeeds, then `threading.Thread(...).start()` raises `RuntimeError("can't start new thread")` when the OS refuses a thread. Nothing releases the lock.
   - **Failure scenario:** every later start answers 409 "A dispatch is already running" until the service restarts, although no dispatch runs. This is the only path that leaves the lock held, and it is unlikely.
   - **Fix:** `try: Thread(...).start() except BaseException: running.release(); raise`.
   - **Test:** monkeypatch `threading.Thread.start` to raise, then assert `not service.running.locked()`.

2. **`agent/tests/test_service.py:310` (`monkeypatch.undo()` in `test_an_error_on_the_api_path_clears_the_busy_flag`): the test switches off every autouse guard for its second half.**
   - **Defect:**
     - `monkeypatch` is one object per test, shared with `conftest.py`'s autouse fixtures.
     - `undo()` therefore also restores `DATABASE_URL`, the Langfuse and model keys (`no_live_services`), `RESUMESCREENER_AGENT` and `agent_service.send` (`agent_calls`), `RESUMESCREENER_DB` (`client`) and `models.openrouter_models` (`no_models_list`).
     - The second `start(agent)` then runs a real `run_dispatch` with all of those restored.
   - **Why it is harmless today:**
     - The backend's engine was already built on the temp database at `db.init()`, and `db.engine()` returns that cached engine.
     - `empty_queue` leaves nothing to screen, so no model, Langfuse or sign-off call is made.
   - **Risk:** if either condition changes, the test reaches the shell's live services. That breaks the intent of rule 14 ("Tests reach no live process").
   - **Fix:** break the call inside `with monkeypatch.context() as m: m.setattr(api, broken, fail)`, or save and restore only that attribute, and drop the re-patch of `api.backend`.

3. **`docs/STATUS.md:116-117`: two command bullets repeat each other.** "`uv run -m agent`: prints its usage; … `uv run -m agent APP-5001` screens one application alone" is followed by a separate `uv run -m agent APP-5001` bullet. Fix: drop the clause from the first bullet.

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?**
  - N from 1 to 25: `StartDispatch` (`backend/schemas.py:305-306`), reused by the service.
  - One dispatch at a time: the service's `running` lock (`service.py:65`) and the backend's `start_run`.
  - Skipping applications being resumed: the dispatcher's `list` (`dispatcher.py:80`).
  - The dashboard repeats the N limit (Important 1).
- **For each failure that must not spread, what happens when each call on its path fails? Is there a test?**
  - The service can't be reached: 503, nothing written (`agent_service.py:45-46`). Tested in the backend and in e2e through the stand-in's `/down`.
  - The service answers 409: relayed (`:47-48`). Tested.
  - The service answers any other error: 502 (`:49-50`). Tested.
  - `stop_running_runs`, `start_dispatch_run` or `finish_run` fails in the thread: logged, lock released. Tested, parametrized.
  - `dispatch` raises: the run is finished, lock released. Tested.
  - A resume fails: the application is removed from `resuming`. Tested.
  - The thread fails to start: lock leaked, no test (Minor 1).
  - The service accepts but fails before creating a run: the page polls indefinitely (Known limit).
- **Is any logic, wording, limit or backend path written twice? Is error text matched as a string?**
  - The 1 to 25 limit is written twice (Important 1).
  - `StartDispatch` is shared, not duplicated.
  - Backend paths are only in `api.ts` and `agent/api.py`, plus `agent_service.py` for the service.
  - No error text is matched in the product. The 409 detail is relayed, not matched.
- **Do the agent's tools sit in one module, apart from the harness?** Yes. There are no tool changes, and the service calls only `dispatcher.run_dispatch`.
- **Are the agent's instructions a goal, inputs and a definition of done?** Unchanged this stage.
- **Does anything act on more than it owns?**
  - `run_dispatch` stops every running run. Inside the service that is guarded by the lock, so only a run a kill left running, or one whose `finish_run` failed, is stopped. That is acceptable.
  - The dispatcher no longer carries on an application the service is resuming. One residual window remains, between the sign-off's commit and `resuming.add` in the service's background task. It is in Known limits, and the idempotent release covers it.

## Agent file Check lines that apply

- **Each guard, and every other writer of the same state:**
  - The busy lock is taken only in `start_dispatch` and released only in `dispatch_and_log`.
  - The `resuming` set is written only by `resume_and_log` and read only by `list_work`.
  - A dispatch can list an application only if it is in progress at list time. A resume is triggered only by a sign-off, which moves an application from `waiting_for_sign_off` (never listed) to `in_progress`. So the snapshot at list time cannot miss a later resume, except for the documented window.
- **Each guard counting items in flight, and every exit freeing its slot:**
  - The lock is freed on success, on an error in any API call and on an error in the graph.
  - It is not freed if the thread fails to start (Minor 1).
  - A kill ends the process, and the lock with it.
- **Lazily built resources:** `checkpoints.shared()` is still built at service startup and in `dispatch` before the fan-out.
- **Signature changes:** `build`, `dispatch` and `run_dispatch` gained an optional `skip`, so every existing call in tests and docs still runs. STATUS dropped the `python -c run_dispatch(3)` command, and no other doc in `docs/`, `labs/` or `scripts/` calls it.
- **Tests at the harmful moment:** the 409 test holds a real dispatch open with an event, and every failure test checks that the next start is accepted.

## Earlier findings

- **SWARM_PLAN 4** (`stop_running_runs` on every accepted start, not at startup; busy flag cleared in a `finally`): fixed. `dispatcher.py:164` and `service.py:58-59`, both tested.
- **SWARM_PLAN 1-3, 5 and 6, and the Phase 1/2 minors:** fixed in earlier phases, and nothing in this stage regresses them.
- **SWARM_2 Important 1** (the pool built before the fan-out): still holds (`dispatcher.py:150`).
- **SWARM_2 Minors 1-5:** still fixed.
- **SWARM_2 declined: the service's resume racing a dispatch on the same application.** Now addressed by the `resuming` set. The window it leaves is in Known limits.
- **SWARM_2 declined: Ctrl-C on `run_dispatch` marks the run finished.** In the service, a shutdown kills the daemon thread before the `finally`, so the run stays `running` and the next accepted start stops it. That is acceptable.
- **SWARM_1 Minors 1-3:** still fixed.

## Declined to judge

- **A backend timeout (5 s) after the service has accepted the start would answer 503 "isn't running" while a dispatch starts.** The service's handler only takes a lock and starts a thread, so I found no realistic way for it to take 5 s.
- **`answer.json()["detail"]` on a 409 that isn't JSON:** only this service answers on that address, and it always sends JSON.
- **Two tabs, where another tab's start finishes between this tab's polls, so this tab's start may settle on the other run:** this needs concurrent recruiters. It is a narrower form of the old Known limit.
- **A single failed poll replaces the queue page with an error for good:** that is in Phase 2's `QueuePage` and this stage didn't touch it.
- **`test_an_accepted_start_runs_a_dispatch_with_n_and_the_resuming_set` compares the sets by equality, so a snapshot copy would also pass:** a snapshot taken at the start, rather than at list time, differs by milliseconds.
- **The brief says "When the service starts, it marks any dispatch … still running as stopped", and the plan departs from it:** the departure is justified by SWARM_PLAN finding 4, which shows a startup call would race the backend.
- **Browser check without the Playwright MCP server:** the departure is recorded, and I can't run a browser.
- **`npm run check`:** I can't run it. I rely on the orchestrator's figures: ruff and pyright clean, pytest 298 at 98.70% coverage, vitest 60, Playwright 13.

## Process gaps

- **Important 1:** rule 8 in `docs/CODE_STANDARDS.md` already forbids this. What failed is that a plan criterion was written against a rule, and the build followed the criterion rather than stopping. I propose two lines:
  - For `docs/PROCESS.md` Planning: "Check every success criterion against `docs/CODE_STANDARDS.md`; a criterion that needs a rule broken (such as the dashboard checking a limit before sending) is rewritten so the backend's refusal, shown by the dashboard, meets it."
  - For `.claude/agents/code-review-agent.md` Check: "Does any plan departure or Known limit record a broken rule from `docs/CODE_STANDARDS.md`? A recorded breach is still a finding; the plan is fixed instead, or the student is asked."

## Verdict

**Not ready until Important 1 is fixed.** The fix is small: rewrite the criterion, drop the dashboard's check of the limit, make the backend's refusal readable (or serve the limit from the backend), and update the vitest and e2e spec. Fix Minors 1 and 2 in the same change; each is a few lines.

Otherwise the stage is sound:
- the busy lock is freed on every path once the thread runs;
- nothing is written before the service answers;
- the skip set is read at list time and closes the race noted in SWARM_2, apart from the documented window;
- polling ends once the new dispatch appears;
- the stand-in and specs are Windows-safe.

## What was done

- Important 1: the builder removed every bound from the dashboard (no check, no `min`/`max`, no message; N is sent as typed). The limit and its message live once in `backend/schemas.py` (`MIN_AT_ONCE`, `MAX_AT_ONCE`, `AT_ONCE_MESSAGE`), and a narrow `RequestValidationError` handler answers `/api/dispatches` with a 422 whose detail is that string; other routes keep FastAPI's list detail. The plan criterion now reads "The queue page shows the backend's refusal of N outside 1 to 25", and the Known-limit line recording the breach is gone. Vitest and the e2e spec assert the backend's message, and the stand-in gets no call.
- Minor 1: `agent/service.py` releases the lock if `thread.start()` raises. The builder's first test patched `threading.Thread.start` for every thread, which also stopped the test client's worker thread, so it passed without the fix; the orchestrator rewrote it to replace only the service's thread class, and checked it fails without the fix.
- Minor 2: `monkeypatch.context()` in place of `monkeypatch.undo()`.
- Minor 3: the duplicated STATUS bullet is gone.
- Process: both proposed lines added (`docs/PROCESS.md` Planning, and the agent file's Check).
- The fixes were reviewed again: `docs/reviews/SWARM_3_FIX.md`.
