# Code standards

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary. It is necessary where the spec says a failure must not spread, such as one application stopping the run: guard that at one boundary, around every call on the path, not only the first.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. TypeScript: strict mode, never `any`.
7. Never let a protected attribute, or a guess at one, reach a decision: not in code, prompts or tests.
8. Business rules live in the backend, which refuses what breaks them. An agent's tools call the backend and add no rules of their own, and the dashboard never repeats a rule or a limit: it shows what the backend returns.
9. One module talks to the backend on each side (`agent/api.py`, `dashboard/src/api.ts`): one function per operation, returning data and raising an error on a refusal. Nothing else builds a backend path or matches error text.
10. Write each piece of logic once. Before writing a helper, search for one; never give two functions the same name.
11. Agent code keeps tools and harness apart: the tools in one module, with run state passed through `create_agent(..., context_schema=...)` and `ToolRuntime`; the middleware, streaming and reporting elsewhere.
12. An agent's instructions give the goal, what to work from and what done looks like, plus the judgment the backend cannot check. They are not numbered workflows and never restate how the backend checks a rule; they may state a limit or a definition the agent needs to plan its work, such as the cap or what a to-do state means.
13. Every check-then-write on shared state runs in one transaction that holds the write lock before the check, on every endpoint that writes those rows (`db.connection()` takes it).
