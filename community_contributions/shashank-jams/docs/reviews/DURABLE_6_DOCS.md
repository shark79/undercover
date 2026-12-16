# Code review: DURABLE Phase 6, the docs part

**What I read:** the diff (`/private/tmp/claude-501/s/867049544944/scratchpad/durable_6_docs.diff`) and all five docs in full: `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `docs/STATUS.md`. I also read `docs/DURABLE.md`, `docs/PLAN_DURABLE.md` (the design, Decisions and Phase 6), and `docs/reviews/DURABLE_5.md` and `DURABLE_5_FIX.md`. To check the docs against the code I read `package.json`, `playwright.config.ts`, `conftest.py`, `.env.example`, `backend/{db,settings,seed,agent_service}.py`, `backend/main.py` (every endpoint), `agent/{service,checkpoints,graph,screener,main,__main__,tracing,feedback}.py`, the tool list in `agent/tools.py`, `scripts/benchmark.py` (its env handling) and `grep`s of `dashboard/src`. I changed nothing, ran nothing, and did not open `data/evals/`.

## Critical

None.

## Important

None.

## Minor

**1. SPEC says everything the agent does on an application is traced, but some of it isn't.** `docs/SPEC.md:19`
- Tracing comes only from `config_for` → `traced()` (`agent/screener.py:20-25`), and that config is used only for graph invokes.
- Two paths call the backend directly, outside the graph, with no Langfuse callback:
  - In `try_carry_on`, the "screened, not paused" branch calls `graph.release(application_id)` (`agent/screener.py:154-155`).
  - The queue agent's own calls are not traced at all (`agent/main.py:36-38`).
- **How it shows:** the `sign_off` node's read fails (a Known limit). The next run then releases that rejection with no trace, so its Langfuse session has no "after the sign-off" part. The backend still records the `release` step.
- **Fix:** reword it to match the brief, for example "Each application the agent screens is traced, including work that carries on after a pause." Or add a STATUS Known limit saying a direct release by a later run isn't traced.

**2. SPEC leaves out the brief's fallback for when the agent isn't running.** `docs/SPEC.md:17`
- SPEC says the agent will "release the rejection as soon as a recruiter signs off on the dashboard". Brief item 3 adds: "If the agent isn't running at that moment, it picks the application up the next time it runs."
- The code does this: `backend/agent_service.py:24-26` records the "next run picks this up" step, and `carry_on_stopped` releases every screened application not yet released (`agent/main.py:61-66`).
- **Fix:** add ", or the next time it runs if it isn't running then".

**3. The Ctrl-C limit is in STATUS, but not under Known limits.** `docs/STATUS.md:16`
- Phase 6 lists "Ctrl-C in a queue run finishes the current application ... A kill stops it partway." under Known limits (`docs/PLAN_DURABLE.md:336`).
- STATUS describes it correctly, but only in the queue-agent bullet. The other four Known limits the plan names are all there (lines 108, 113, 115).
- **Fix:** add one line to Known limits, or leave it and tick the plan line as covered by line 16.

## Checked and matching the code

- **SPEC's Rules are unchanged.** The diff's only hunk in SPEC (`@@ -14,6 +14,9 @@`) adds three lines to "The pilot", lines 17-19. Rules (lines 31-37) are untouched.
- **PROCESS.md:3**
  - `npm run dev` starts the backend, the dashboard and the service: `package.json:10` runs `concurrently` on `dev:backend`, `dev:dashboard` and `dev:agent`.
  - `npm run seed` is `uv run --env-file ../../.env -m backend.seed` (`package.json:14`). `db.reseed()` drops the whole `resumescreener` schema, the checkpointer's tables with it, so "stop `npm run dev` first" is right.
- **TECH_STACK**
  - SQLAlchemy Core, the `resumescreener` search path, and `pool_size=4, max_overflow=0` (`backend/db.py:135-143`).
  - SQLite in every test: `conftest.py:37-51` removes `DATABASE_URL`, and `playwright.config.ts:30` sets it to "".
  - `run_queue(cap, llm, screener_llm)` and `screen_application(id, run_id, llm)` have those signatures.
  - The step limit of 60 is `STEP_LIMIT` (`screener.py:15`), and there is a thread per attempt (`uuid4` at `:124`).
  - The sync `PostgresSaver` on a pool of at most 4 connections, or `InMemorySaver` without `DATABASE_URL` (`agent/checkpoints.py`), with `durability="sync"` (`screener.py:47,52`). The graph waits with `interrupt()` (`graph.py:145`).
  - The feedback wrapper and the stop on a repeat (`feedback.py:97-110`, `graph.py:86-102`). The screen is forced through `force_screen` in the `agent` node (`graph.py:119`).
  - The service is at `settings.agent_url()`, default `http://127.0.0.1:8102` (`backend/settings.py:7`, `agent/service.py:52-55`).
  - The Langfuse session is `<app>-<thread>` (`agent/tracing.py:18`).
  - `.env.example` lists `DATABASE_URL` and the Langfuse keys.
- **CODE_STANDARDS**
  - Rule 11's four parts exist and are kept apart: `api.py`; `tools.py` with 9 tools on `ToolRuntime`; the harness in `main.py`, `graph.py`, `feedback.py` and `screener.py`; and `service.py`.
  - Rule 13: every writing endpoint uses `db.connection()`, and so does `agent_service.resume_after_sign_off`. Every read-only one uses `db.reader()` (`backend/main.py`, all 20 routes checked). `connection()` takes `pg_advisory_xact_lock` on Postgres and `BEGIN IMMEDIATE` on SQLite (`db.py:150-181`).
  - Rule 14's list of services matches `conftest.py`: the env keys, `agent_calls` and a fresh checkpointer for each test.
- **STATUS**
  - The backend's statuses, idempotent screen, release and count, and `fail_screening` refusing a screened application (`main.py:341-501`).
  - `in_progress_in` counts only unscreened applications (`:272-284`), and `finish_run` fails only those (`:627-628`).
  - `db.init()` leaves in-progress work alone (`db.py:273-283`).
  - The sign-off's background task, and the unreachable step on `httpx.HTTPError` (`agent_service.py`).
  - Carrying on: `carry_on_stopped`'s scope and its `STOPPED` summary (`main.py:13-69`). `carry_on`'s dispatch (`screener.py:141-181`). The service's 202, its checkpointer built at startup, and its paused-only resume (`service.py`, `screener.py:184-203`).
  - The "never starts or carries on the model's work" line follows Decision 1 word for word.
  - `.env` is loaded only in `agent/__main__.py`, `agent/service.py` and `scripts/benchmark.py`. The benchmark drops `DATABASE_URL` (`benchmark.py:95`).
  - The e2e ports 8110, 5283 and 8112, and the stand-in for the service (`playwright.config.ts`).
  - The dashboard has no Release button, and `ReleasePanel` shows when it was released and who signed off.

## Review questions (`docs/PROCESS.md`, Reviewing)

- **Where is each business rule enforced?** This stage changes no code. The docs put every rule in the backend (`main.py` `submit_screen`, `release_decision`, `fail_screening`, `calculate_months`, `in_progress_in`) and say the graph and tools apply none, which matches `graph.py:132-146` and `tools.py`.
- **Failure paths and tests:** no code change. The docs' failure-path lines (STATUS 10, 16, 18-20, 112-115) agree with `screener.py`, `main.py` and `agent_service.py`.
- **Anything written twice, or error text matched as a string?** Nothing in these docs restates a limit that disagrees with the code. The port 8102 appears in the docs and in `settings.py` only.
- **Tools in one module, apart from the harness?** Yes, and the new rule 11 says so accurately.
- **Instructions free of restated backend rules?** Not touched by this stage.
- **Does anything act on more than it owns?** The docs state Decision 1's scope correctly (STATUS:16, 108).

## Earlier findings

- DURABLE_5_FIX Minor 1 (the `screen_application` docstring): fixed, `agent/screener.py:117-122`.
- DURABLE_5_FIX Minor 2 (the assertion that can't fail): fixed. `test_the_service_builds_its_checkpointer_once_before_any_request` now asserts only the one build before any request (`agent/tests/test_carry_on.py:348-360`).
- DURABLE_4 Minor 2 (the Known limit for a failed `sign_off` read): done, `STATUS.md:113`.
- DURABLE_5 Minor 4 (STATUS drift): stays fixed (lines 16, 23, 114).
- DURABLE_5's note that `PROCESS.md:3` still said two processes: fixed.

## Declined to judge

- **Whether the claims the live checks will test hold on Supabase:** `search_path` through the pooler, at most 12 connections, and traces on both sides of the sign-off. That is the paid part of Phase 6, not yet run.
- **How Ctrl-C behaves in a queue run on Windows:** platform-specific, as in DURABLE_5. STATUS describes the macOS/POSIX behaviour.
- **SPEC's "our records are kept in a hosted database":** true only with `DATABASE_URL` set. I read it as the business's intent, not a code claim.

## Process gaps

None. There are no Critical or Important findings.

## Verdict

**Ready to proceed.** The five docs describe the product as it now is, and SPEC's Rules are unchanged. The three Minors are one-line wording fixes. Fold them in before committing the docs, then run the paid live checks after the student's go. They need no further review.

## What was done

- Minor 1: SPEC says each application the agent screens is traced, including work that carries on after a pause; a STATUS Known limit says a release made directly by a later run, outside the graph, isn't traced.
- Minor 2: SPEC adds the brief's fallback: the next time the agent runs, if it isn't running when the recruiter signs off.
- Minor 3: the Ctrl-C limit is under Known limits too.
