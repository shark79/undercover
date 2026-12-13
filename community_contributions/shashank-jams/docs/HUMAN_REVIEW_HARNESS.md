# Review of the agent code after the harness build

ResumeScreener is moving from a pilot towards production. Every check is green, but the agent code is not fit for a PR: it has shortcuts and failure paths I can't accept.

From reviewing `agent/`:

1. **One bad application can still stop the run.** `screen_application` says it is the one place that catches a failure, but its try covers only `work()`. `fail_if_unfinished` and `report` call the backend unguarded, and `report` uses `next()` with no default. A backend error at that point escapes to the queue agent and ends the whole run, which `docs/HARNESS.md` item 5 forbids. `forces_schema` fetches OpenRouter's model list outside any try, so a hiccup there fails every application instead of falling back to "checked". `api.call` assumes every error body is JSON.
2. **There are two ways to call the backend.** `api.call` returns text and encodes refusals as a string. Raw `api.backend()` clients are used elsewhere. `"Refused ("` is string-matched in 7 places, `json.loads(api.call(...))` is repeated, and the application paths are rebuilt in several files. There should be one api module, with one function per backend operation, that returns data and raises a refusal error. Turning a refusal into text for the model happens in one place.
3. **The same logic is written more than once:** the queue status lookup, the waiting filter, the "where it stands" wording in both `accepted` and `report`, and the model-name default. There are also two different functions called `work`.
4. **Business rules live only in the agent.** The run's cap and the rule that only an application that failed twice is left for a recruiter are checked inside the tools, and the backend accepts any to-do list. Deterministic rules belong in the backend, as `docs/SPEC.md` says. Check too whether the cap holds when the model hands over several applications in one turn.
5. **Starting a run fails any application in progress**, including one being screened on its own in another terminal.
6. **The harness and the domain are mixed together.** The tools are closures built inside functions, and `screener.py` holds the tools, the harness and the reporting at once. LangChain 1.x passes run state through `create_agent(..., context_schema=...)` with tools taking `runtime: ToolRuntime[...]`, so all the tools can sit together in one module.
7. **Both instructions are step-by-step scripts.** `screen.md` is ten numbered steps, and it restates rules the backend already owns (K4, the score). An agent needs a goal, what to work from and what done looks like, not a workflow. Otherwise we would just write code.

Please follow these steps:
- Confirm that each issue exists, and work out how it got past the process.
- Fix them, with a test for each failure path in 1, 4 and 5, on a stub model.
- Look for the same problems in the backend, the dashboard and the tests.
- Run `npm run check`, and do a live run capped at five applications after reseeding.
- Update `docs/PROCESS.md`, `docs/CODE_STANDARDS.md` and `docs/STATUS.md` so this cannot happen again, and tell me what you changed.