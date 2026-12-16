# Code review: DURABLE Phase 2 fixes

I read the diff, `backend/db.py`, `backend/main.py` (`record_step` and every `db.` call), `backend/tests/test_store.py`, `conftest.py`, the helpers in `test_screening.py`, `docs/STATUS.md`, `PLAN_DURABLE.md` Phase 2, `docs/CODE_STANDARDS.md`, `DURABLE_2.md` and the agent file. I checked the library behaviour in the installed SQLAlchemy 2.1.9 and psycopg source. I could not run anything, so the check results are the caller's.

## What is still wrong

No Critical or Important findings. Three Minor ones:

1. **`npm run seed` fails when the schema doesn't exist yet** (`backend/db.py:306`).
   - The defect: `DROP SCHEMA resumescreener CASCADE` has no `IF EXISTS`.
   - When it happens: on a Supabase project where `resumescreener` was never created, or was dropped by hand, `reseed()` stops with `schema "resumescreener" does not exist` before `init()` runs. Someone new who follows `STATUS.md:92` and runs `npm run seed` before `npm run dev` hits this.
   - Fix: `DROP SCHEMA IF EXISTS`. The SQLite branch's `drop_all` already checks first.
2. **The `assert` in `add_step` can go** (`backend/db.py:219-230`).
   - It is safe. A single-row `INSERT … VALUES … RETURNING` always returns one row on both databases. If `python -O` removed the assert, `record_step` would still get the row.
   - It exists only so pyright accepts `RowMapping | None` as a row, and it needs a `noqa: S101` to pass ruff.
   - Fix: `conn.execute(text(...), params).mappings().one()` returns a `RowMapping` (it raises if there isn't exactly one row), so the assert and the `noqa` both go (rules 1 and 4).
   - The extra `application_id` in `RETURNING` is harmless, because pydantic ignores extra fields in `Step`.
3. **The reseed test doesn't check its setup worked** (`backend/tests/test_store.py:90-92`).
   - `submit` and the sign-off post don't assert their status codes. Today they succeed: a reject with every knock-out passing is accepted (`test_screening.py:59`), and REC-01 can sign off.
   - But if either were refused later, the `(None, None, None)` check would pass without testing anything.
   - Fix: assert `sign_off` is set before calling `db.reseed()`.

## Your three questions

**1. REPEATABLE READ in `reader()` is set correctly, before the transaction begins.**
- `engine().connect()` doesn't start a transaction yet. `_set_connection_characteristics` (`engine/default.py:906-925`) refuses only inside a SQLAlchemy transaction, and none has begun.
- The DBAPI connection is idle at that point. The psycopg pre-ping runs in autocommit and then switches autocommit back off (`dialects/postgresql/_psycopg_common.py:183-196`). So psycopg's own check (`psycopg/_connection_base.py:252-266`) doesn't raise.
- psycopg then sends `BEGIN ISOLATION LEVEL REPEATABLE READ` just before the first real SELECT (`_connection_base.py:545-566`), so the snapshot is taken at that read.
- The setting is undone when the connection goes back to the pool. The undo is registered on the pool's record of the connection (`default.py:932-934`) and runs at checkin (`pool/base.py:790-793`), after the pool's rollback (`_finalize_fairy`, `:1051`).
- So a pooled connection that a writer takes next is back at READ COMMITTED, and `connection()`'s lock-then-check still works.

**2. Creating the schema and tables inside the locked transaction is sound.**
- `pg_advisory_xact_lock` needs no schema.
- On the first connection to an engine while the schema is missing, `select current_schema()` (`dialects/postgresql/base.py:3973-3974`) returns NULL, so `dialect.default_schema_name` is None.
  - Nothing reads it today; it matters only for SQLAlchemy reflection.
  - Note for Phase 4: it stays None until the next `connect()`. The checkpointer uses its own psycopg connection, so it isn't affected.
- How `create_all` checks for existing tables: it calls `has_multi_table` with `schema=None`, which filters on `pg_table_is_visible` (`base.py:3983-4006`, `4037-4042`). That is worked out at each statement from the search path. Postgres recomputes the search path after `CREATE SCHEMA` in the same transaction, so:
  - the existing-table check sees the new schema;
  - an unqualified `CREATE TABLE` lands in `resumescreener`.
- Your live run after `npm run seed`, which drops the schema, tested exactly this path.
- Two `init()`s at once wait for each other on the lock. The second one then sees the first one's committed schema and tables, because each statement at READ COMMITTED takes a fresh snapshot.

**3. The `assert` in `add_step`:** see Minor 2. It is correct, but `.one()` makes it unnecessary.

## Earlier findings (DURABLE_2)

- **Important 1:** fixed.
  - `STATUS.md:5` says how to reset each store and that an old SQLite file has no `runs.number`.
  - `STATUS.md:92` gives the reseed commands.
  - The Check line is in the agent file at line 39.
- **Minor 1:** fixed (`db.py:192-197`). Verified above.
- **Minor 2:** fixed (`db.py:282-285`). Verified above.
- **Minor 3:** fixed. `record_step` calls `add_step` (`main.py:333`), and the INSERT is written once.
- **Minor 4:** fixed. The SQLite listener is now `begin_immediate`.
- **Minor 5:** fixed. The reseed test now covers screens, months and sign-offs; Minor 3 above is about its setup.
- **The Declined live Postgres write paths:** now covered by your Supabase round trip.
- **`test_durable.py`:** still kept out of this stage, as required.

## Verdict

**Ready to commit and proceed to Phase 3.** The fixes are correct on both databases, and the REPEATABLE READ and DDL-under-lock changes behave as intended in the installed library code. Minor 1 is worth taking now. Minors 2 and 3 are one line each.

## Declined to judge

- Whether Postgres serialises `CREATE SCHEMA` under the lock in practice: I checked it by reading only. No test reaches Postgres, which rule 14 requires.
- The `-c search_path` startup option through Supabase's pooler: it depends on the pooler port in `.env`, which I didn't read. Your live run shows it works.

## What was done

- Minor 1: `DROP SCHEMA IF EXISTS`.
- Minor 2: `add_step` uses `.mappings().one()`; the assert and its `noqa` are gone.
- Minor 3: the reseed test asserts the screen is accepted and the sign-off saved before it reseeds.
