# Review: SWARM_3_FIX, the fixes for docs/reviews/SWARM_3.md (Phase 3 of docs/PLAN_SWARM.md)

**Reviewed against:** `docs/reviews/SWARM_3.md`, `docs/PLAN_SWARM.md` Phase 3, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` "Reviewing", and `docs/STATUS.md`.

**How I reviewed it:** I loaded `superpowers:requesting-code-review` and followed its reviewer template. I read the whole Phase 3 diff (`/private/tmp/claude-501/s/867049544944/scratchpad/phase3_all.diff`), then these files in place:
- `agent/service.py`, `backend/main.py` (the handler), `backend/schemas.py`, `dashboard/src/api.ts` and `conftest.py`'s autouse fixtures;
- the lines of `docs/PLAN_SWARM.md` and `docs/STATUS.md` the fixes touched;
- anyio's `_backends/_asyncio.py`, to see which threads the test client creates.

## Strengths

- **The limit is written once.**
  - `MIN_AT_ONCE`, `MAX_AT_ONCE` and `AT_ONCE_MESSAGE` are in `backend/schemas.py:267-269`.
  - `StartRun` and `StartDispatch` both use the two bounds (`:300`, `:308`).
  - A grep of `dashboard/src` finds no bound, no `min`/`max` and no constant. Only test literals remain.
  - `StartDispatchForm` sends `Number(atOnce)` with `noValidate` and shows `error.detail`, which `api.ts:23-27` passes through when it is a string.
- **The validation handler is narrow enough for today's routes.** `backend/main.py:63-68`:
  - It matches the exact path `/api/dispatches`. Only `POST` is routed there, so another method gets Starlette's 405 before any validation runs.
  - Every other path is handed to FastAPI's own `request_validation_exception_handler`.
  - `test_other_operations_keep_fastapis_422_detail` would fail if the handler were applied to every path.
- **The service still refuses out-of-range N when called directly.** The service has no custom handler and uses the same `StartDispatch`. `test_the_service_refuses_n_outside_1_to_25` (0, 26, -1) checks the 422 and that the lock is not held.
- **The backend tests take their cases from their own literals, not from the guard's data.**
  - `test_n_outside_1_to_25_is_refused_before_the_service_is_called` compares against the literal string, not `AT_ONCE_MESSAGE`.
  - Its `pytest.fail` stub raises a `BaseException` that `agent_service` does not catch, so a call to the service would fail the test.
  - The e2e spec checks a real backend's 422 and that the stand-in got no new call.
- **Minor 1 (thread start) is fixed correctly.** `service.py:70-74` releases the lock on `BaseException` and re-raises. Releasing a held, unshared lock from the request thread is valid.
- **Minor 2 (`monkeypatch.undo()`) is fixed.** `test_service.py:126` uses `monkeypatch.context()`, so only the broken `api` attribute is undone. `wait_idle()` runs inside the context, so the dispatch thread has finished before the attribute is restored.
- **Minor 3 (duplicate STATUS bullet) is fixed.** `docs/STATUS.md:116-117` are now separate bullets with no repeated clause.
- **The process gaps from SWARM_3 were applied.** `docs/PROCESS.md:25` (check each criterion against CODE_STANDARDS) and `.claude/agents/code-review-agent.md:49` (a recorded breach is still a finding).

## Critical

None.

## Important

None.

## Minor

1. **`agent/tests/test_service.py:141`: the "only the dispatch thread" test replaces `threading.Thread` for the whole process, not only in the service.**
   - **Defect:**
     - `service.threading` is the `threading` module itself, so `monkeypatch.setattr(service.threading, "Thread", Unstartable)` rebinds `threading.Thread` everywhere.
     - The docstring says "the test client's own threads still start". That is true today only because anyio's `WorkerThread` subclasses the original `Thread`, bound at import (`anyio/_backends/_asyncio.py:48, 1044`).
     - Any code that calls `threading.Thread(...)` at runtime would hit `Unstartable`, for example `asyncio`'s `shutdown_default_executor` or a `ThreadPoolExecutor` growing.
     - The patch is also still active when the `agent` fixture tears down. The autouse fixtures in `conftest.py` request `monkeypatch`, so it is set up before `agent` and undone after it. `TestClient.__exit__` therefore runs with the patch in place.
   - **Failure scenario:**
     - The test passes for the right reason today. It fails without the fix, as the orchestrator checked.
     - It becomes a flaky or misleading teardown error if a dependency starts creating a plain `Thread` at runtime, for example if anyio, Starlette or the lifespan starts using the loop's default executor.
     - This is the same class of problem as the earlier global `Thread.start` version, only narrower.
   - **Fix:** limit the patch to the service module, for example `monkeypatch.setattr(service, "threading", SimpleNamespace(Thread=Unstartable))`. The service touches `threading` only for `Thread` after import (`running` was built at import). Then make the docstring say so.

2. **`docs/PLAN_SWARM.md:195`: the Phase 3 plan line still describes the input as "a number input, 1 to 25, 3 to start".** The input now has no bounds (`StartDispatchForm.tsx`), and the rewritten criterion and departures say the page sends N as typed. `docs/PROCESS.md` "Improving" step 4 asks for every line in `docs/` that states the changed rule to be updated in the same change. Fix: "N (a number input, 3 to start, sent as typed) and Start dispatch, with the backend's refusal, the 409 or the 503 shown".

## Review questions (docs/PROCESS.md)

- **Where is each business rule enforced?**
  - N from 1 to 25: `StartDispatch` (`backend/schemas.py:307-308`), and the same schema in the service (`agent/service.py:20, 63`). The message is built from the same constants (`:269`).
  - One dispatch at a time: `service.running` (`service.py:65`) and `start_run`.
  - The dashboard checks nothing.
- **For each failure that must not spread, what happens when each call on its path fails? Is there a test?**
  - The thread fails to start: lock released, error re-raised (`service.py:70-74`). Tested (`test_service.py:134-144`, see Minor 1).
  - API-path errors: tested inside `monkeypatch.context()`.
  - Graph error: tested.
  - Service down: 503. Service busy: 409 relayed. Any other service error: 502. Each is tested.
- **Is any logic, wording, limit or backend path written twice? Is error text matched?**
  - The limit and its message are written once (`schemas.py:267-269`). The dashboard has none.
  - The test literals are deliberate.
  - No error text is matched. `api.ts` passes a string detail through unchanged.
- **Do the agent's tools sit in one module?** Unchanged.
- **Are the instructions a goal, inputs and a definition of done?** Unchanged.
- **Does anything act on more than it owns?** No change from SWARM_3.
  - The handler takes over only the one path's validation errors.
  - The thread-start fix releases only the lock this request took.

## Agent file Check lines that apply

- **Each guard, and every other writer of the same state:** the lock is now also released on the start-failure path. It is still taken in one place and released in `dispatch_and_log` or in the start failure, never both, because the thread never ran.
- **A test of a guard taking its cases from the guard's data:** no. The cases (0, 26, -3, -1, `{}`) and the expected message are literals.
- **Plan departures that record a broken rule:** none now. The departure at `PLAN_SWARM.md:217` records the fix, not a breach.

## Earlier findings

- **SWARM_3 Important 1 (the dashboard repeated 1..25):** fixed. The form has no bounds, the backend's 422 is a readable string built from the schema constants, the criterion was rewritten at `PLAN_SWARM.md` (the "shows the backend's refusal" line), and the vitest and e2e assert the backend's message.
- **SWARM_3 Minor 1 (lock leaked if the thread fails to start):** fixed, with a test that fails without the fix. Minor 1 above is about how that test patches.
- **SWARM_3 Minor 2 (`monkeypatch.undo()`):** fixed (`test_service.py:126`). No `undo()` remains in the Python tests.
- **SWARM_3 Minor 3 (duplicate STATUS bullet):** fixed (`STATUS.md:116-117`).
- **SWARM_3 process gaps:** applied (`PROCESS.md:25`, agent file `:49`).
- **SWARM_PLAN, SWARM_1 and SWARM_2 findings:** nothing in the fixes touches them, so they stay as SWARM_3 recorded them.

## Declined to judge

- **A malformed JSON body or a non-JSON content type on `/api/dispatches` gets "N must be a whole number from 1 to 25.":** the handler doesn't tell a body-parse error from a range error. Only a hand-written client can send one, the message is still a refusal of the body, and `docs/STATUS.md` states the 422 the same way.
- **The handler keys on `request.url.path`, not on the matched route:** a future route at the same path with other validation would get the N message, and a `root_path` deployment (Week 3) could change the path string. Neither exists in this build.
- **The vitest's "2.5" and "" cases check that the page sends them and shows a stubbed refusal, but no backend test sends 2.5:** pydantic's lax `int` refuses a fractional float, and this is outside what the fixes changed.
- **`npm run check`:** I can't run it. I rely on the orchestrator's figures: pytest 300 at 98.52%, vitest 59, Playwright 13, exit 0.

## Process gaps

There are no Critical or Important findings, so no rule is required. For the class of mistake behind Minor 1 (a "narrow" test patch that is really process-wide), I propose one Check line for `.claude/agents/code-review-agent.md`:
- "Does a test patch an attribute reached through a module the code imports (`service.threading.Thread`, `mod.time.sleep`)? That rebinds it for the whole process, the fixtures' teardown included; patch the importing module's name instead."

## Verdict

**Ready to proceed.**
- All four SWARM_3 findings are fixed.
- The handler is limited to the one path and leaves other routes' 422 unchanged.
- The service still refuses N outside 1 to 25 on its own.
- The new tests would fail if the fixes were reverted.
- The two Minors are each a line or two and can go in the next commit: scope the `Thread` patch to the service module, and update the plan line that still gives the input bounds.

## What was done

- Minor 1: the test patches the service's own name (`monkeypatch.setattr(service, "threading", SimpleNamespace(Thread=Unstartable))`), so no other thread in the process is touched; it still fails without the fix (checked) and passes with it.
- Minor 2: the Phase 3 plan line now reads "N (a number input, 3 to start, sent as typed) and Start dispatch, with the backend's refusal, the 409 or the 503 shown".
- Process: the proposed Check line is added to `.claude/agents/code-review-agent.md`.
