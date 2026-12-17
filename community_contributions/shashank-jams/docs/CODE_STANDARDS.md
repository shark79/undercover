# Code standards

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary. It is necessary where the spec says a failure must not spread, such as one application stopping the run: guard that at one boundary, around every call on the path, not only the first. When the failing call is itself the cleanup, catching it is not enough: do the cleanup as one idempotent call that no optional write can skip, and say what state is left if it still fails.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. TypeScript: strict mode, never `any`.
7. Never let a protected attribute, or a guess at one, reach a decision: not in code, prompts or tests.
8. Business rules live in the backend, which refuses what breaks them. An agent's tools call the backend and add no rules of their own, and the dashboard never repeats a rule or a limit: it shows what the backend returns.
9. One module talks to the backend on each side of the product (`agent/api.py`, `dashboard/src/api.ts`): one function per operation, returning data and raising an error on a refusal. Nothing else in the product builds a backend path or matches error text. The offline tools in `scripts/` are outside the product and may keep their own client, so `scripts/evaluate.py`, the one reader of `data/evals/`, stays apart from the agent.
10. Write each piece of logic once. Before writing a helper, search for one. Never give two functions in one module, or two functions that do different jobs, the same name; the agent's api and tool functions share the backend's operation ids on purpose.
11. Agent code has four parts, kept apart: the backend client (`agent/api.py`); the tools, in one module, with run state passed through `context_schema` and `ToolRuntime`; the harness (the screener's graph, whose nodes take the middleware's place, with its reporting, and the dispatcher that works applications through one function, `screener.work`); and the service, the agent's entry point the backend calls.
12. An agent's instructions give the goal, what to work from and what done looks like, plus the judgment the backend cannot check. They are not numbered workflows and never restate how the backend checks a rule; they may state a limit or a definition the agent needs to plan its work, such as a limit or what a status means.
13. Every check-then-write on shared state runs in one transaction that holds the write lock before the check, on every endpoint that writes those rows, on SQLite and Postgres alike (`db.connection()` takes it). Read-only endpoints use `db.reader()` and take no lock.
14. Tests reach no live process: an autouse fixture removes or stubs every outbound address and key a test could reach (database, agent service, model, tracing). A test of that fixture sets the keys itself first, from its own list and never the fixture's, at a wider scope, so it fails if the fixture goes or drops a name, whatever the shell or `.env` holds, and never requests that fixture by name, so it fails if the fixture stops being autouse.
15. Settings a test or script changes per run, such as the database path or URL, are read when they are used, never cached at import.
