# A swarm of screeners and a scoreboard

From the head of talent acquisition, with our Tech team. Our version of the course's `labs/week2day4_product_SWARM.md`, with applications in place of claims.

SIDENOTE: For consistency with the course, please read `labs/week2day4.ipynb` at the root of the repo and build the dispatcher in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

## Where we're heading

Our applications arrive in batches, and a busy morning brings a whole queue at once. Today the queue agent hands the applications to the screener one at a time, so a queue of 25 takes about 15 minutes. Choosing which application goes next is a fixed rule that doesn't need a model.

We also can't see how well the agent is doing. Nobody can say how often it agrees with our recruiters, what a screen costs or how long it takes without reading the traces in Langfuse. And we want to know whether running several screeners at once is better than one: the work is the same, so in theory it costs the same, but we want to see the time, the cost and the quality side by side.

## What we want

1. **A dispatcher in place of the queue agent.** A dispatch works every application left in progress and every waiting application, oldest submitted first, with up to N screeners working at once. Code chooses the applications and keeps track of the run, with no model. Each application is screened by the screener as it is today, with its progress saved, its pause for a sign-off and its recovery after a restart.

2. **Problems are put right.** An application that hits a rate limit or a timeout waits and carries on from where it got to, as the same attempt, and one that is still hitting them after its waits stays in progress for the next dispatch. An application that fails with any other error goes back to the queue and the same dispatch tries it once more, and one that fails twice is left for a recruiter, as today. One bad application never stops the dispatch, and no application is ever screened or released twice.

3. **Starting a dispatch from the dashboard.** On the queue page a recruiter chooses N, the number of screeners at once, from 1 to 25 with 3 to start with, and starts a dispatch. Only one dispatch or evaluation runs at a time, and a second start is refused while one is running. The run panel shows each of the dispatch's applications and where it stands. When the dispatch finishes, the panel shows a summary built from our records, with no model writing it: how many applications were approved, rejected and held, each rejection waiting for a sign-off, and each application left for a recruiter or still in progress. If the agent's service isn't running, the start says so.

4. **Cost and time for every application.** Record the tokens and the cost of each model call, as OpenRouter reports them, and the time the agent spends working on each application, which leaves out any wait for a recruiter's sign-off. Record them with the dispatch or evaluation they happened in, or with no run when there is none, so that each run's totals are its own, failed attempts included. The run panel shows the dispatch's model cost and time.

5. **Evaluations.** On a new Scoreboard page, a recruiter starts an evaluation with N screeners at once on one of our two labelled sets, whole or just its five `tiny` applications. The evaluation set is the 25 applications of the queue, with the recruiters' decisions in `data/evals/decisions.json`. The held-out set is in `data/evals/held_out_applications.json` and `data/evals/held_out_decisions.json`.

   An evaluation screens its own copies of the applications, through the same dispatcher and screener as a dispatch. The copies never show in the queue, a dispatch never carries them on, and nobody can sign them off: a copy's page has no sign-off form, a rejection waiting for a sign-off counts as finished, and its saved progress is cleared. An evaluation that stopped partway shows as stopped.

   Each evaluation records its set, N, the model and the reasoning effort, and for each application the agent's decision, score and rationale, with its cost and time.

6. **The scoreboard.** The Scoreboard page lists the evaluations, newest first, with these measures for each:
   - `decision_accuracy`: the agent's decision matches the recruiter's;
   - `accuracy`: the decision, the knock-outs, the critical ratings and the score band all match the answer key, as `scripts/evaluate.py` checks them today;
   - the cost of mistakes, from our agreed costs: a wrongful rejection (the agent rejects what the recruiter approved or held) costs $2,000, a wrongful approval (the agent approves what the recruiter rejected or held) $150, a needless hold (the agent holds what the recruiter decided) $40, and a right decision nothing. A recruiter's sign-off earns no credit: the agent is charged in full;
   - the straight-through rate: the share of applications not held;
   - the model cost, in all and per application;
   - `seconds`: the time from the first application starting to the last one finishing;
   - the slowest application: the longest time any one application took;
   - seconds per application: the average.

   An application the agent didn't decide counts as a hold. Each evaluation opens to its applications, with the recruiter's decision beside the agent's, the misses easy to spot and each application linked to its page.

   The scoreboard is how we compare one screener 25 times with 5 at once and 25 at once: evaluations of the same set at N = 1, 5 and 25, each run enough times that one run's luck can't decide it.

7. **The whole run in Langfuse.** Each application keeps its own session in Langfuse, as it does today, and every application's trace is tagged with its dispatch or evaluation, so a whole run can be found together. Each evaluation is also recorded as a Langfuse experiment on a dataset for its set, as in `labs/week2day1.ipynb`: one item per application with its scores, and the run's measures, its retries included, as run-level scores. The dataset items hold the applications, never the recruiters' decisions.

8. **GPT-6 Luna at low effort by default.** The agent uses `openai/gpt-6-luna` with low reasoning effort by default, as in the course's labs, in place of medium. `MODEL_NAME` still chooses another model, which runs with no reasoning effort set, and a run records that as none.

9. **A notebook for the durable build**, `labs/week2day3_durable.ipynb` in this folder, so the team can try it without the dashboard. With `npm run dev` running on Supabase, it draws the screener graph; screens applications alone, in queue order, until one comes back waiting for a sign-off, stopping after a set number of tries if none does; signs it off through the backend's API and watches the agent's service release it; lists the thread's saved checkpoints from Supabase; and finds the application's session in Langfuse. It uses the product's own code and doesn't copy it.

## Our Tech team's choices

- **The dispatcher** is a fifth part of the agent, `agent/dispatcher.py`, beside the four in `docs/CODE_STANDARDS.md`, and it runs evaluations too. It is a LangGraph graph with no model, as in the lab: a node that lists the applications to work and fans out with one `Send` per application, and a worker node, with `max_concurrency` set to N. The worker calls one function in the harness with the application's id and its run, which carries on an application in progress or starts a waiting one. That function is the only place the dispatcher touches the screener, so that later we can point it at the agent in the cloud. Each application keeps its own thread, as it does today, never a shared thread or a subgraph, because an application can wait days for a sign-off: the screener graph is invoked as a graph of its own, and doesn't inherit the dispatcher's config, callbacks or checkpoint namespace. The dispatcher saves no progress of its own: each application saves its own, and the next dispatch finishes what a stopped one left. A dispatch skips an application the service is already resuming after a sign-off.
- **The run's limit is the backend's.** The backend's check that a run screens one application at a time becomes the run's own N: a run allows up to N applications with no screen in progress at once. The check is changed, not bypassed.
- **Retries are bounded:** the OpenAI client retries a call at most 3 times (`max_retries=3`, down from 5), and the worker's `RetryPolicy` tries a node at most 3 times, so no screen retries forever.
- **Retries:** the worker has a `RetryPolicy` whose `retry_on` is LangChain's `ModelRateLimitError` and `ModelTimeoutError`, which the harness function lets through without settling the application, so a retry carries it on from its last saved step. That's safe because the backend never screens or releases an application twice. When the retries run out, the worker's `error_handler` leaves the application in progress for the next dispatch, so no error stops the dispatch. Any other error fails the application as it does today. Each run also records how many calls the OpenAI client retried on its own.
- **The checkpointer:** LangGraph's `PostgresSaver` holds a lock around every read and write, so each application's run gets a saver of its own on the process's shared pool. One saver shared by 25 screeners would make them take turns.
- **Connections:** the screeners in a process share its connections and wait for one rather than fail. Keep each process at 4 at most, since the free plan allows 15 through the session pooler across all of them. Every write to the backend takes one lock for the whole database; report what that costs at N = 25.
- **The agent's service** starts dispatches and evaluations. The backend asks it through `backend/agent_service.py`, passing N and the set in the call, and writes nothing the service needs before it. The service answers at once, or refuses with a 409 while a run is going, then creates the dispatch or evaluation through the backend and works in the background. When the service starts, it marks any dispatch or evaluation still running as stopped. The dashboard reaches the service only through the backend, and the screener gets no tool for starting a run.
- **The answer key:** seeding stores the held-out applications, out of the queue, and the recruiters' decisions in tables of their own, which no application operation reads. The backend scores each evaluation from its own records, and the agent's service never asks for the decisions. You may open `data/evals/` for this change. Each copy gets a new id, written into its record too. The scoring rules are written once, and `scripts/evaluate.py` uses the same code.
- **Cost** comes from OpenRouter's `usage.cost` on each model reply, as in the lab, and the screener graph's model node records it through a backend operation, including the call that forces the screen into shape.
- **Langfuse:** tag each application's trace with its run's id, with `langfuse_tags` in the metadata.
- **What goes:** the queue agent and its middleware, `backend/instructions/queue.md`, the to-do list (`write_todos`, its table and its end-to-end test) and `uv run -m agent` without an application id. Seeding on Supabase drops the old to-do table too. `uv run -m agent APP-5001` still screens one application. The run panel shows the dispatch's applications, and the instructions page shows the screener's instructions.
- **Windows:** everything `npm run dev` starts must work on Windows too (`docs/PROCESS.md`).

## What stays the same

- The rules in `docs/SPEC.md`, including the sign-off for rejections other than on K4's answers. Update its sections on working the queue and on what the team needs to see, and leave its Rules alone.
- The screener's graph, tools and instructions, apart from recording cost and time and the default model.
- The API rules in `docs/TECH_STACK.md`: every operation has an `operation_id`, a one-line docstring and no optional inputs.
- Tests never call a model, and the code follows `docs/CODE_STANDARDS.md`.
- `npm run seed` rebuilds everything, as it does today, so it empties the scoreboard too. Evaluations screen copies and need no reseed.

## What done looks like

- `npm run check` is green with `.env` moved out of the way. Tests on a stub model cover each new behavior: never more than N applications worked at once; an application that hits a rate limit carrying on as the same attempt with one screen, and staying in progress without stopping the dispatch when the retries run out; an application that fails going back and being tried once more in the same dispatch; a second start refused; the summary built from the records; cost and time recorded with their run, leaving out a wait for a sign-off, and including the forced-screen call; the screener's checkpoints under the root namespace and its trace apart from the dispatcher's; an evaluation leaving the queue as it was, with its rejections waiting for sign-off counted as finished and their progress cleared, and its measures matching ones worked out by hand; `get_application` on an evaluation's copy holding nothing from the recruiters' decisions; and a sign-off refused on a copy. The end-to-end tests check that starting a dispatch and an evaluation on the dashboard reaches the stand-in for the agent's service with N, and that the scoreboard shows an evaluation the test plays out through the API.
- After one `npm run seed`, with `npm run dev` running and the default model, checked through the Playwright MCP server:
  - Start a dispatch at N=3 and stop it partway with `kill -9` on every process listening on port 8100 (uvicorn's reloader and its worker, from `lsof -ti tcp:8100`, or the Windows equivalent on a Windows machine), which makes `npm run dev` stop the others, then start `npm run dev` again. A dispatch at N=25 then carries on the applications left in progress as the same attempts, and works the rest with 25 at once, which the applications' start times show. Its run takes well under the sum of its applications' times. Comparing applications worked from the start, each takes about as long as at N=3; if they are slower, report where the time goes, keeping to 4 connections. Rejections waiting for a sign-off wait, and a sign-off still releases within five seconds. No application fails for want of a database connection, and during the dispatch Supabase shows no more than 12 connections whose user is postgres in `pg_stat_activity`, through the Supabase MCP server.
  - Evaluations of the evaluation set at N = 1, 5 and 25, and one of the held-out set's five `tiny` applications at N=5, appear on the scoreboard with every measure, and the queue page's counts are the same before and after them. `docs/STATUS.md` records the comparison as a table, with a short answer to "one screener 25 times, or 25 screeners once?".
  - Through Langfuse's API, the applications of the N=25 dispatch are found together by its tag.
  - `labs/week2day3_durable.ipynb` runs top to bottom.
- `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md` (where these runs replace the five-application cap), `docs/CODE_STANDARDS.md` and `docs/STATUS.md` describe the product as it now is, and `docs/STATUS.md`'s Known limits no longer says applications are screened one at a time.

## Planning

Follow `docs/PROCESS.md`, but write this plan to `docs/PLAN_SWARM.md` and tick it off there. Start with the default model and the cost and time, then the dispatcher in place of the queue agent, then starting it from the dashboard, then the evaluations and the scoreboard, then the notebook. For the live runs with the real model, reseed once first and keep to the runs above, with the student's go-ahead on cost first.
