# Code review: DURABLE Phase 2, our records on Supabase

## Scope and method

I read the diff (`/private/tmp/claude-501/s/867049544944/scratchpad/durable_2.diff`) and every file it touches, in full: `backend/db.py`, `backend/main.py`, `backend/settings.py`, `backend/seed.py`, `backend/tests/test_store.py`, `backend/tests/test_queue.py`, `package.json`, `playwright.config.ts` and `pyproject.toml`. I also read `conftest.py`, `e2e/reset-db.ts`, `.env.example` and `backend/schemas.py` (`Step`). The docs I read were `docs/PLAN_DURABLE.md` (all of it), `docs/DURABLE.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md`, `docs/TECH_STACK.md`, `docs/STATUS.md`, `docs/SPEC.md` (searched) and the three earlier reviews (`DURABLE_PLAN.md`, `DURABLE_PLAN_2.md`, `DURABLE_1.md`).

I checked library behaviour in the installed source:
- sqlalchemy 2.1.9: `engine/base.py:292-565` (`execution_options` changes the Connection in place), `:1100-1203` (`_begin_impl` fires the `begin` event before `do_begin`, and commit and rollback call the DBAPI methods), `engine/default.py:943-954`, and `dialects/sqlite/pysqlite.py:219-240,673-712` (QueuePool and `check_same_thread=False` for file databases).
- psycopg 3.3.9: `types/string.py:200-207` (a `str` is sent with an unknown OID).

I did not open `data/evals/` or `.env`. I could not run anything, so I took the check results from the caller.

## Strengths

- **The SQLite lock is SQLAlchemy's documented pysqlite recipe, done correctly.** `isolation_level = None` is set on connect, and the `begin` listener emits `BEGIN IMMEDIATE` (`db.py:151-158`). The listener runs inside `_begin_impl` before any statement (`base.py:1154-1158`), and commit and rollback still reach the DBAPI. So every `connection()` takes the write lock before its first check. `test_two_starts_of_one_application_at_once_give_one_success` would fail without it: with a deferred BEGIN, SQLite's deadlock detection raises `OperationalError` in one thread, and `outcomes` ends up with one entry.
- **The Postgres lock is right for READ COMMITTED.** `pg_advisory_xact_lock` is the first statement (`db.py:177-182`). Every later statement takes a fresh snapshot after the lock is granted, so a second writer sees the first writer's commit.
- **Rule 15 holds.** `settings.py` reads each variable when it is called, and `init()` rebuilds the engine through `connect()`, disposing the old one. `test_each_test_gets_its_own_database` would catch a cached engine: the second database would show 24 waiting, not 25.
- **Every SQLite-only construct is gone:** `INSERT OR REPLACE` became a delete and an insert, `last_insert_rowid()` became `RETURNING`, and `rowid` became `runs.number`, set as the highest plus one under the lock (`main.py:525-532`).
- **The latest-run test is a real test.** All three runs share one `started_at` second, so ordering by time alone would fail it.
- **The engine test makes no network call.** It checks psycopg, the pool of 4 with no overflow, and the search path by patching `psycopg.connect`.

## Critical

None.

## Important

**1. An existing SQLite database breaks the run endpoints, and nothing says to reset it.**
- **Where:** `db.py:86-97` and `:274` (`metadata.create_all` never alters a table that already exists), `main.py:527` and `:594`. The evidence is the dev file `backend/resumescreener.db`. Its `CREATE TABLE runs` has `run_id TEXT PRIMARY KEY,` followed directly by `cap`, and there is no `number` column (checked by grepping the file).
- **The defect:** on a database made before this stage, `init()` succeeds, but two endpoints fail:
  - `POST /api/runs` fails with "table runs has no column named number".
  - `GET /api/runs/latest` fails with "no such column: number".
- **Failure scenario:** someone without `DATABASE_URL` (the default path, or the student switching back to SQLite) runs `npm run dev`. The queue page's run panel gets a 500 on every poll, and `uv run -m agent --cap 5` dies at `start_run`.
  - `npm run seed` doesn't help them, because its `--env-file ../../.env` points it at Supabase.
  - Only `uv run -m backend.seed`, or deleting the file, fixes SQLite.
- **Fix:** add a line in `docs/STATUS.md` like the existing one on `STATUS.md:5` ("A database made before … has no run_id or started columns"): "A SQLite database made before DURABLE Phase 2 has no `runs.number`: reseed it with `uv run -m backend.seed`." Also replace "To reseed: stop the backend, delete `backend/resumescreener.db`" (`STATUS.md:90`) with `npm run seed` for Supabase and `uv run -m backend.seed` for SQLite. This belongs in PROCESS step 4, which is still to come.

## Minor

1. **On Postgres, the reader's queries don't all see the same moment** (`db.py:185-191`).
   - On SQLite, the deferred `BEGIN` holds a SHARED lock, so all of a reader's queries see the same state. On Postgres, the transaction runs at READ COMMITTED, and each statement takes its own snapshot.
   - `application()` reads the row, then the sign-off, screen and months, in separate statements (`main.py:152-176`). A commit in between can show status `waiting_for_sign_off` together with the sign-off, or status `in_progress` together with the screen. `list_applications` can do the same.
   - In this stage that is a one-poll blip on the dashboard. Phase 4 and 5 dispatch on status plus screen (`after_tools`, `carry_on`), where a torn read sends the agent down the wrong branch. The backend still refuses the wrong call, so the cost is a wasted call and a confusing line.
   - **Fix:** in `reader()` only, call `conn.execution_options(isolation_level="REPEATABLE READ")` when the dialect is postgresql. Do not apply it to `connection()`: under REPEATABLE READ the snapshot would be taken at the advisory-lock statement, before the lock is granted, and the check would read data from before the previous writer committed.
2. **The DDL runs outside the write lock** (`db.py:243-244`, `:274`).
   - `CREATE SCHEMA IF NOT EXISTS` and `metadata.create_all` (check, then create) run before `connection()`. Two processes initialising an empty schema at once can both try to create a table, and on Postgres one of them fails with a duplicate-relation or `pg_type` unique violation.
   - That needs two concurrent `init()`s on Supabase, such as `npm run seed` while the dev backend reloads, so the risk is narrow.
   - **Fix:** run `metadata.create_all(conn)` inside `with connection() as conn:`. DDL is transactional on both databases, and the advisory lock needs no schema.
3. **The step INSERT is written twice** (rule 10, "Write each piece of logic once"). `record_step` (`main.py:333-342`) repeats `add_step`'s INSERT (`db.py:209-219`) and only adds `RETURNING`. Have `add_step` return the row (`one_row(... RETURNING ...)`), and call it from `record_step`.
4. **Two functions that do different jobs share a name** (rule 10). The `begin` listener inside `sqlite_engine` (`db.py:156`) shares its name with `main.begin` (`main.py:266`), which moves an application to in progress. Rename the listener `begin_immediate`.
5. **The reseed test doesn't cover all of its criterion.** The plan asks for a reset with "no screens, steps or runs" (`PLAN_DURABLE.md:189`). `test_reseeding_resets_a_worked_queue` creates only a start step and a run, so it would still pass if screens, months or sign-offs survived a reseed. Submit a screen (with `count` and `submit` from `test_screening`) before reseeding, and assert that `screen` and `months` are `None` afterwards.

## Note on the working tree (not this stage)

`backend/tests/test_durable.py` is now in the working tree. It is Phase 3's tests, and it is not in this diff. It imports `backend.agent_service`, which doesn't exist yet, and uses an `agent_calls` fixture that isn't in `conftest.py`. With it present, `uv run pytest` fails at collection, so the "176 passed" result must come from before the file was added. Keep it out of Phase 2's commit: lefthook's pytest runs on the working tree, untracked files included.

## Review questions (docs/PROCESS.md, Reviewing)

- **Where is each business rule enforced?** Unchanged, in the backend endpoints of `main.py`. This stage moves only the storage. The write lock is in `db.connection()` (`db.py:170-182`). The dashboard and the agent are untouched.
- **For each failure that must not spread, what happens when each call fails, and is it tested?**
  - The plan names no new failure path for Phase 2.
  - If Supabase can't be reached when the backend starts, `build_engine`'s `CREATE SCHEMA` raises (`db.py:243`) and the backend doesn't start. That is acceptable.
  - If Supabase fails in the middle of a request, the backend answers 500, the agent's `api.call` raises `Refused(500)`, and the existing guards handle it.
  - No Postgres failure test exists, which follows from "no network in tests".
- **Is anything written twice? Is error text matched?** The step INSERT (Minor 3). No error text is matched.
- **Do the agent's tools sit in one module?** Untouched by this stage.
- **Are the instructions a goal, inputs and done?** Untouched.
- **Does anything act on more than it owns?**
  - `reseed()` drops only the `resumescreener` schema (`db.py:296`), never UnderCover's. That is intended, the checkpointer's future tables included.
  - `DROP SCHEMA` takes no advisory lock, so it relies on `npm run dev` being stopped, as `seed.py`'s docstring says. `STATUS.md` must say so too (plan line 180).

## Other checks from the agent file

- **Every writer of the locked rows:**
  - Every endpoint that writes uses `db.connection()`: start, run start, fail, steps, months, screen, sign-off, release, `start_run`, todos and finish.
  - `init()` writes through `connection()` too.
  - The only writes outside the lock are the DDL (Minor 2) and the reseed drop.
- **The readers really are read-only.** I checked `list_applications`, `get_application`, `get_candidate_history`, `get_screening_input`, `list_steps`, `get_latest_run` and `get_run`. Each reaches only `row_for`, `screen_for`, `months_for`, `application()` and `run_out()`, and every one of those only selects. No endpoint writes inside `reader()`.
- **The reader on SQLite:**
  - The deferred `BEGIN` takes SHARED on the first SELECT and never asks to upgrade, so it can't deadlock with a writer.
  - A writer's COMMIT waits, at most for pysqlite's 5-second timeout, for any open reader to finish. Readers are short, so that is fine.
  - `test_a_read_does_not_wait_for_a_write_in_progress` would fail after 5 seconds with "database is locked" if the reader took `BEGIN IMMEDIATE`. Its `COUNT(*) == 25` assertion doesn't depend on isolation, which is fine for what the test claims.
- **SQL portability:** every statement is portable. On Postgres, the `INSERT … SELECT :run_id, COALESCE(MAX(number), 0) + 1, :cap, :at FROM runs` parameters arrive with an unknown OID (`string.py:207`) and resolve to text, and the int parameters cast implicitly. `at` and `number` are non-reserved words in Postgres, and `RETURNING` needs SQLite 3.35 or later, which Python 3.12 ships.
- **`.env` loading:**
  - `dev:backend` and `seed` now load `../../.env`, which gives the backend `DATABASE_URL` (intended) and the model and Langfuse keys. The backend imports nothing that reads those keys.
  - Playwright passes `DATABASE_URL: ""`, and `settings.database_url()` treats an empty value as unset. The tests remove it, and the benchmark drops it.
  - `.env.example` lists `DATABASE_URL`.
- **Connections:** at most 4 (`pool_size=4`, `max_overflow=0`). `pool_pre_ping` opens no extra connections.
- **Docs:** `STATUS.md` hasn't been updated for this stage yet, which is PROCESS step 4. When it is, it needs:
  - Supabase or SQLite;
  - reads that take no lock;
  - `npm run seed`, with `npm run dev` stopped;
  - the old-database line from Important 1;
  - the Commands list replacing "delete `backend/resumescreener.db`".

## Earlier findings

- **DURABLE_PLAN Important 5 (when the engine reads its settings):** fixed (`db.py:263-274`, `settings.py`). The test is `test_store.py:20-27`.
- **DURABLE_PLAN Important 6 (the benchmark on Supabase):** fixed in Phase 1. `benchmark.py:95-97` works with the new `init()`.
- **DURABLE_PLAN Minor 8 (`runs.number`):** fixed, as the highest number plus one under the lock (`main.py:525-532`).
- **DURABLE_PLAN Minor 9 (the schema and seeding):**
  - The schema is created if missing (`db.py:243-244`).
  - The "stop dev before seeding" note is in `seed.py:3-4`, and still has to go into `STATUS.md`.
  - The checkpointer part belongs to Phase 4.
- **DURABLE_PLAN Minor 10 (reads hold the lock):** fixed with `reader()`. One query per application was kept deliberately.
- **DURABLE_PLAN_2 Declined (the SQLAlchemy claims):** now verified against 2.1.9, as listed under Scope and method. The test confirms the psycopg `options` setting.
- **DURABLE_PLAN_2 Declined (the `CREATE SCHEMA` race):** still open, and now Minor 2.
- **DURABLE_1 Minor 3 (`.env.example`):** fixed. It lists the Langfuse keys and `DATABASE_URL`.
- **The other findings from all three reviews:** they belong to Phases 1 and 3-5, which are reviewed on their own.

## Declined to judge

- **The Postgres write paths, live:** the live checks covered only seed and list. `start_run`'s `INSERT … SELECT`, `record_step`'s `RETURNING`, the sign-off insert and lock contention have not run on Supabase. I believe they work, but a free curl round trip would show it: start a run, start an application in it, post a step, finish the run, then `GET /api/runs/latest`.
- **Whether the Postgres advisory lock serialises in practice:** no test can reach Postgres. I reviewed it by reading only.
- **The e2e suite after the `playwright.config.ts` change:** the caller didn't report `npm run e2e`.
- **Whether `uv run --env-file` fails when `../../.env` is missing:** I couldn't check uv's source here. The course always has a root `.env`.
- **The prepared statements psycopg makes through Supabase's pooler:** that depends on which pooler port is in `.env`, which I didn't read. The live list of 25 (more than 5 executions of one query on one connection) suggests it works.
- **The hard-coded "25 applications waiting" in `seed.py:12`:** it is correct for the final data.
- **`labs/week1day4.ipynb`, which reads `backend/resumescreener.db` directly:** it is outside the product. It reads stale data once the dev backend is on Supabase.

## Process gaps

- **Important 1:** no rule or check covers a schema change against a database that already exists. Add a Check line to `.claude/agents/code-review-agent.md`: "When a stage adds or changes a table's columns, does an existing database (the dev SQLite file, a live Supabase schema) still work, or do `docs/STATUS.md` and its reseed command say how to reset it?"

## Verdict

**Ready to proceed once the fixes below are in.** The locking, the reader and the settings all hold. The lock is taken before every check on both databases, and `reader()` is used only on endpoints that only read. Before ticking the phase and committing:
- Fix Important 1 with the `STATUS.md` lines in PROCESS step 4, and add the Check line above.
- Keep `backend/tests/test_durable.py` out of the commit, or the hook's pytest fails.

The Minors are each a line or two. Minor 1 (REPEATABLE READ for the Postgres reader) is the one most worth taking before Phase 4, which dispatches on what the reader returns.

## What was done

- Important 1: `docs/STATUS.md` says how to reset each store (`npm run seed` for Supabase, `uv run -m backend.seed` for SQLite, with `npm run dev` stopped), and that a SQLite file made before this phase needs a reseed. The process gap's Check line is in `.claude/agents/code-review-agent.md`.
- Minor 1: `reader()` uses REPEATABLE READ on Postgres, so one read sees one moment.
- Minor 2: the schema and the tables are created inside `connection()`, under the write lock.
- Minor 3: `add_step` returns the new row with `RETURNING`, and `record_step` calls it.
- Minor 4: the SQLite listener is `begin_immediate`.
- Minor 5: the reseed test submits a screen and signs it off first, and checks that the screen, the count and the sign-off are gone.
- Declined, now checked: on Supabase, after `npm run seed`, a run, a start in it, a count, a step (its `RETURNING` row), a screen, a sign-off, a release, a finish, and a second run that `GET /api/runs/latest` returns, all succeeded with no error in the backend log. `npm run e2e` passed 9 with the dashboard as committed.
