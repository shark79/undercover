# Rejections that wait, and work that survives a restart

From the head of talent acquisition, with our Tech team.

SIDENOTE: For consistency with the course, please read the course's `labs/week2day3.ipynb` at the root of the repo and build the solution in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

## Where we're heading

ResumeScreener moves to the cloud next month. Before then we want the agent's work traced, our records in a hosted database, and an agent that can wait for people and carry on after a restart.

The months tool from our team's experiment in `labs/week2day1.ipynb` is already in the product (`backend/months.py`). The experiment's tracing isn't: today nothing the agent does in the product reaches Langfuse.

Today, when the agent rejects an application that needs a recruiter's sign-off, its work on the application ends. A recruiter signs off later and releases the rejection by hand on the dashboard, but the agent never comes back to the application. If the agent is stopped partway through an application, by a crash, a restart or Ctrl-C, the work it has done is lost: the backend fails the application when it next starts, counting an attempt, and the application starts again from scratch. A run killed outright stays unfinished, and no new run can start until the backend restarts.

## What we want

1. **Tracing in Langfuse.** Trace every application the agent screens in Langfuse, as in `labs/week2day1.ipynb`. Everything that happens on one application should be easy to find together, including work that carries on after a pause.

2. **Our records on Supabase.** Move the backend's database to the Supabase database in `DATABASE_URL` in the repo's `.env`, the session pooler connection string from today's lab. Reseeding must work on Supabase, with one command. The tests keep running on SQLite and need no network.

3. **A sign-off picks the application back up.** When the agent rejects an application that needs a sign-off, it stops and waits for a recruiter, keeping everything it has worked out. As soon as a recruiter signs off on the dashboard, the agent picks the application up from where it stopped and releases the rejection. Between the sign-off and the release, the application shows as in progress. If the agent isn't running at that moment, it picks the application up the next time it runs. The release records who signed off and when. A recruiter can only sign off for now; overturning a rejection comes later. The system still blocks releasing a rejection without a sign-off, whatever the agent does.

4. **Work survives a restart.** If the agent is stopped partway through an application, it carries on with that application from where it got to the next time it runs, and that doesn't count as a new attempt; its months count stands. An application that fails with an error still goes back in the queue and starts afresh, as it does today. A queue run that was stopped is finished by the next run.

5. **Nothing happens twice.** No application is ever screened or released twice. A step can run again after a restart, so the backend treats a repeat of a screen or release already recorded for the application as done, and returns the application. A different decision on a screened application is still refused.

## Our Tech team's choices

- **The screener** becomes a hand-written LangGraph graph, with its own state, nodes and edges, in place of `create_agent`. The queue agent stays on `create_agent`. The graph keeps what the middleware does today: every step recorded on the application (each section read included), a failed call's exact error and a correct example returned to the model, two identical failures ending the attempt, the screen forced where the server can force it, and a step limit of 60.
- **Releasing** is a step of the graph for every approve and every rejection: straight after the screen when no sign-off is needed, and after the sign-off when it is. A hold ends the graph with nothing released. The graph waits for a sign-off with LangGraph's `interrupt()` when the backend says a screen needs one, and never applies the sign-off rules itself. The screener loses its `release_decision` tool, and its instructions change to match. The dashboard no longer releases; it shows when the release happened. A sign-off records who signed off and when, and releases nothing.
- **Progress** is saved after every step with LangGraph's Postgres checkpointer, in the same Supabase database, with `durability="sync"`. The agent stays synchronous, with the synchronous checkpointer, because async Postgres connections don't work with Windows' default event loop.
- **The agent's service** is a small web service of its own, the agent's entry point, which `npm run dev` starts beside the backend and the dashboard. Its address is `RESUMESCREENER_AGENT` in the environment, or `http://127.0.0.1:8102`. The backend calls it after each sign-off, and it picks that application back up. `uv run -m agent` still starts runs, and a run first carries on with any application that was stopped or signed off while the agent was away. `uv run -m agent APP-5001` still screens one application alone. In the cloud the agent will run as a service like this, separate from the app. The service is a part of the agent of its own, beside the backend client, the tools and the harness in `docs/CODE_STANDARDS.md`, and the graph's nodes take the place of the middleware.
- **A sign-off** reaches the agent only once it is saved. The backend doesn't wait for the release, and the sign-off stands if the agent can't be reached.
- **The database:** the backend uses Supabase only when `DATABASE_URL` is in its environment. `npm run dev` passes `.env` and the tests never do. Use SQLAlchemy Core, so each query is written once for SQLite and Postgres. Every check-then-write still holds the write lock before the check, on both. Keep all our tables, the checkpointer's included, in a schema of their own, `resumescreener`, set on the Postgres connection so the queries stay the same on SQLite. The free plan allows 15 connections at once through the session pooler, across every process and every product on the project, so use at most 4 connections in each process, and don't run UnderCover against the same project during our live runs.
- **Langfuse:** the keys are in `.env`. Each application's work goes in one Langfuse session, named after the application and its thread.
- **Windows:** everything `npm run dev` starts must work on Windows too (`docs/PROCESS.md`).
- **The Supabase MCP server** is set up for Claude Code, read-only and limited to our project, so you can look at the tables as you build.

## What stays the same

- The rules in `docs/SPEC.md`, including the sign-off for rejections other than on K4's answers. Update its section on the pilot's way of working to match this change, and leave its Rules alone.
- The sign-off settings in `data/company.json` and the recruiters who may sign off in `data/recruiters.json`, read by the backend.
- The months count and its checks in `backend/months.py`.
- The API rules in `docs/TECH_STACK.md`: every operation has an `operation_id`, a one-line docstring and no optional inputs.
- Tests never call a model, and the code follows `docs/CODE_STANDARDS.md`.
- The agent never sees `data/evals/`.
- The dashboard works as it does today, apart from what this change needs.

## What done looks like

- `npm run check` is green with `.env` moved out of the way, so it needs no Supabase, Langfuse or OpenRouter. It has tests on a stub model for each new behavior: the pause before releasing a rejection that needs a sign-off; an approve, and a rejection on K4's answers, released straight after the screen; a hold ending with nothing released; a sign-off resuming the application and releasing it once; an application stopped partway carrying on from its last step with the same attempt, its months count and one screen; an application that fails with an error starting afresh; a repeated screen or release counting as done; and a different decision still refused. The end-to-end tests check that a sign-off on the dashboard reaches the agent's service, using a stand-in for it on port 8112, so they never reach the one `npm run dev` starts; the Python tests cover the resume and the release.
- After reseeding Supabase, a run capped at five applications on the default model works five applications. A rejection waits for a sign-off; if none of the five is one, screen applications alone until one is. Signed off on the dashboard through the Playwright MCP server, it shows as released within five seconds, with the recruiter and the time.
- A run killed after an application's first steps carries on with the same thread the next time, with the attempts unchanged and one screen.
- During the live run, Supabase shows no more than 12 connections, counting the connections in `pg_stat_activity` whose user is postgres, through the Supabase MCP server.
- Through Langfuse's API, the signed-off application's session has traces from before and after the sign-off.
- `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `docs/STATUS.md` describe the product as it now is.

## Planning

Follow `docs/PROCESS.md`, but write this plan to `docs/PLAN_DURABLE.md` and tick it off there. Bring in the tracing first. For any live run with the real model, reseed first and cap the run at five applications.
