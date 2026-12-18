# Plan: a swarm of screeners and a scoreboard

From `docs/SWARM.md`, our version of the course's Week 2 Day 4 brief. Revised after the plan review in `docs/reviews/SWARM_PLAN.md`: every Important and Minor finding is fixed below.

SIDENOTE: For consistency with the course, please read `labs/week2day4.ipynb` at the root of the repo and build the dispatcher in the same style as the lab. Where the lab and this brief differ, follow the brief.

## What this build does

Today a run is the queue agent, a model, handing one application at a time to the screener graph. This build replaces it with a dispatcher: a LangGraph graph with no model, in the lab's shape (`list → Send per application → work`, capped by `max_concurrency`), that screens up to N applications at once on the same screener graph. A recruiter starts a dispatch from the dashboard with N from 1 to 25. The backend asks the agent's service, which runs the dispatch and reports every model call's cost and every application's working time back to the backend. The run panel shows them.

Evaluations run the same dispatcher on copies of a labelled set, and a new Scoreboard page lists them with the course's measures: decision accuracy, accuracy, the cost of mistakes, the straight-through rate, model cost, `seconds` (first start to last finish), the slowest application and seconds per application. Evaluations at N = 1, 5 and 25 on the same set answer "one screener 25 times, or 25 screeners once?". A notebook walks through the durable build.

## Why this design

- **The dispatcher is the lab's graph.** `agent/dispatcher.py` builds `list → fan_out → work` on `Dispatch` state (`run_id`, `ids`, and `results` with `operator.add`). `list` asks the backend for the run's work, and `fan_out` returns one `Send("work", id)` each. It is invoked with `{"max_concurrency": N}`. It has no checkpointer, as in the lab: each application saves its own thread, and the backend holds the run, so a killed dispatch is finished by the next one.
- **One harness function is the dispatcher's only door to the screener.** `screener.work(application_id, run_id)` carries on an application in progress, or starts a waiting one, in that run. The `work` node calls nothing else, so the screener can later move to the cloud behind it.
- **The screener runs as a graph of its own, never a subgraph.** I checked LangGraph 1.2.24 here: a graph invoked inside another graph's node with its own checkpointer and `thread_id` saves under the root namespace, which `get_state` and `carry_on` read. It also inherits the parent's callbacks through the context. At first the `work` node called `work()` inside a fresh `contextvars.Context()` to keep the dispatcher's tracing out of the screens; after Phase 5 the student asked for the opposite: the swarm is traced, with each screen nested in it.: the fresh context is gone, the dispatcher's run is traced as `Swarm N=<n>` or `Evaluation N=<n>`, and each screen nests in it under its `work` step. The thread stays the screener's own, at the root namespace. A test checks both.
- **The run's limit is the backend's.** The `runs` table gets `at_once`. `start_run_screening`'s check `if busy:` becomes `if len(busy) >= run["at_once"]:`, where `busy` is the run's unscreened, unparked in-progress applications other than the one being started (so a retry never counts against itself), with the run's row locked (fix stage), so two branches starting together can't both slip past it. A new `carry_on_in_run` operation moves an in-progress application from a stopped run into this one under the same check. `max_concurrency` and `at_once` both come from N, so the graph never asks for more than the backend allows, and a bug that does gets a 409, not an extra screen.
- **What a dispatch works** is the backend's answer to `GET /api/runs/{run_id}/work`: every in-progress application that isn't a copy and was in progress in a run (decision 5), then every waiting one, oldest submitted first, minus any the agent's service is resuming after a sign-off. The service holds that set in memory, since it runs both, and the `list` node removes them.
- **Retries, as Ed's brief sets them:**
  - The OpenAI client retries one call up to 3 times on its own (`MODEL_RETRIES = 3` in `agent/models.py`, down from 5, at the student's request, so with the `RetryPolicy`'s 3 attempts a call is tried at most 12 times before the application is parked). A counter on `openai._base_client`'s "Retrying request" log records counts them, and the run records the total when it finishes. That line is logged at INFO and the logger sits at WARNING by default, so the counter sets the logger to INFO (with no handler of its own printing it).
  - `ModelRateLimitError` and `ModelTimeoutError` pass through `work()` without settling the attempt, on both of its paths: `try_screen` (a fresh start) and `try_carry_on` (a carry-on, which is how every retry runs). Both re-raise those two types before their `except Exception`. The `work` node's `RetryPolicy(retry_on=(ModelRateLimitError, ModelTimeoutError), max_attempts=3)` reruns it after a backoff, and `work()` carries the application on from its last saved step, as the same attempt.
  - When the retries run out, the application is parked (`park_screening`): it stays in progress with its thread and attempt for the next dispatch, but is parked, so it no longer holds one of the run's N slots. Without this, at N=1 a rate-limited application would stop the rest of its dispatch. Starting or carrying an application on clears the flag. Built differently from the first plan: LangGraph runs a node's `error_handler` only after the other branches of the superstep (I checked 1.2.24 with a three-branch graph at `max_concurrency` 1: `start a, start a, start a, start b, start c, handler a`), so at N=1 the others would have been refused by the unparked application's slot before it ran. The `work` node therefore parks the application itself on its last attempt (`Runtime.execution_info.node_attempt`), before re-raising the error, and the node's `error_handler` only turns the error into a result line, so no error leaves the superstep.
  - Any other error settles the attempt as today: the backend counts it and puts the application back in the queue. The `work` node then reads the application. If it is waiting again and its attempts went up, it calls `work()` once more, in the same dispatch. A refused start (a 409 at the limit, or another process got there first) leaves attempts unchanged, so it is reported, not retried. A second failure leaves it for a recruiter (`MAX_ATTEMPTS` is 2).
  - The `work` node catches anything else, so no error leaves the superstep and cancels the `Send`s still pending.
- **Every wait is designed, at N=25.** A branch waits on four shared things. Each waits rather than fails, with a timeout far above any wait the queue can make:
  - The checkpointer's pool (psycopg, 4 connections): `timeout=300` in place of the default 30 seconds.
  - The agent's HTTP client to the backend: 300 seconds in place of 30, since a request may queue behind the backend's pool and lock.
  - The backend's pool (SQLAlchemy, 4 connections): `pool_timeout=300` in place of 30.
  - The backend's locks, after the fix stage below: a write that checks an application locks that application's row, and the N check locks its run's row. Appends lock nothing. (Built first as one `pg_advisory_xact_lock` for the whole database, timed by `GET /api/stats/waits`; evaluations 3 and 4 measured it as the swarm's bottleneck, so the fix stage replaced it.)
- **Each branch gets its own checkpoint saver on one shared pool.** `PostgresSaver` holds a `threading.Lock` around every database call (`langgraph/checkpoint/postgres/__init__.py:485`), and `checkpointer()` is cached once per process, so 25 branches would queue on one lock. `checkpointer()` becomes one cached `ConnectionPool` of 4 per process and one `PostgresSaver` per thread on it (`threading.local`), set up once. LangGraph runs each branch on its own worker thread. Without `DATABASE_URL` it stays one `InMemorySaver` shared by every thread, which the tests need. The pool waits for a free connection rather than fail.
- **Cost and time are recorded in the backend, by run:**
  - The graph's `agent` node passes a small `Meter` callback to both of its model calls: the tool call, and the forced-screen call in `agent/forced.py`, whose reply is never saved in the thread. After the node, it posts one `record_model_call` per call: application, run, input and output tokens, OpenRouter's `usage.cost`, and seconds. The run comes from `ScreenerContext`, which gains `run_id`.
  - `work()`, `screen_alone` and the service's resume each post a `record_work` span (application, run, started, finished) around each graph invoke. The time on an application is the sum of its spans, so a wait for a sign-off, which happens between invokes, is left out. A span cut by a kill is lost (Known limits).
- **The agent's service starts runs.** The dashboard posts to the backend (`start_dispatch`, `start_evaluation`), which calls the service through `backend/agent_service.py` with N and the set, and writes nothing first. The service answers 202, or 409 while it is running something, then creates the run through the backend and works in a background thread. If the service can't be reached, the backend answers 503 "The agent's service isn't running", which the dashboard shows. Each time the service accepts a start, it first marks every run still running as stopped (`stop_running_runs`): the service runs one at a time, so when it is idle any running run is left over from a kill, or from a `finish_run` that failed. (Doing it at startup instead would race the backend, which `npm run dev` starts at the same time.) Its busy flag is cleared in a `finally`, so no error leaves it refusing starts. One run at a time is held twice: the service refuses a second start, and the backend's `start_run` refuses while a run is running.
- **The summary comes from the records.** `finish_run` takes only the client's retry count. The backend writes the summary from its own rows: how many were approved, rejected and held, each rejection waiting for a sign-off, and each application left for a recruiter or still in progress. `finish_run` no longer fails in-progress applications, since an application still hitting rate limits stays in progress for the next dispatch, which carries every in-progress application on.
- **Evaluations screen copies.** `npm run seed` stores the labelled sets in two new tables that no application operation reads: `labelled_applications` (set, original id, `tiny`, record) and `answers` (set, original id, the recruiters' decision). The `tiny` flag is copied from the key onto `labelled_applications` at seed time, so picking the tiny set never reads `answers`. The evaluation set is the 25 queue applications from `data/applications.json`; the held-out set comes from `data/evals/held_out_applications.json`. `start_evaluation` creates the run and one copy per application in `applications`, with id `E<run number>-<original id>`, written into its record too, and `copy_of` set. Every queue reader filters `copy_of IS NULL`. Copies can't be signed off. When the evaluation finishes, the service deletes the saved threads of copies waiting for a sign-off (`delete_thread`), and the scoring counts them as finished, as rejections. A stopped evaluation is never carried on: `work` lists only a dispatch's own applications.
- **The scoring rules are written once.** `backend/scoring.py` holds `check` and `band` (moved out of `scripts/evaluate.py`, which now imports them), plus the cost of mistakes and the run measures. Costs: wrongful rejection $2,000, wrongful approval $150, needless hold $40, right decision $0, and no credit for a sign-off. An undecided application counts as a hold. `GET /api/evaluations` and `GET /api/evaluations/{run_id}` return the measures and the per-application rows. Beside the measures, each evaluation counts its failed attempts, its applications left in progress (parked), and its screens forced by the server and only checked by the tool (from the `submit_screen` step's detail). So a worse score at N=25 can be told apart from rate limits turning forced screens into checked ones, or from applications never screened.
- **The queue agent goes,** as the brief says: `work_queue`, `run_queue`, `carry_on_stopped`, the queue middleware, `QUEUE_TOOLS`, `QueueContext`, `backend/instructions/queue.md`, `update_todos` and its column, and `uv run -m agent` without an id. The runs table loses `cap`, `todos` and `started`. `uv run -m agent APP-5001` still screens one application.
- **The default model is GPT-6 Luna at low effort,** as in the lab. Each run records its model and effort, or `none` with `MODEL_NAME`.
- **Each evaluation is a Langfuse experiment.** When an evaluation finishes, the service records it with Langfuse's `run_experiment`, as in `labs/week2day1.ipynb`, on a dataset per set (`resumescreener-evaluation`, `resumescreener-held-out`), created on first use with one item per original application: `{"application_id": ...}` as input and no expected output, since the answer key stays in the backend. The experiment's task makes no model call: it returns the copy's stored result (decision, score, cost and seconds, and where its screen is: the evaluation's session and the observation `screen <copy id>`), so the experiment mirrors the evaluation, not a second run. Item scores come from the backend's scoring (`decision_correct`, `correct`, `mistake_cost`, `llm_cost`, `seconds`), and run-level scores are the evaluation's measures with its retries: client retries, failed attempts and parked applications. The experiment is named `Swarm N=<n>` with the run id as its run name. Langfuse 5.2.0 has no public call to link a past trace to a dataset run, so the experiment item names, in its output, the evaluation's session (the run's id) and the screen's observation `screen <copy id>` in the evaluation's trace, rather than being the screen's trace (changed after Phase 5 with the swarm trace; it was the per-copy session `<copy id>-<thread id>`, which a nested screen no longer gets). A failed upload is logged and never fails the evaluation.
- **The queue page shows dispatches only.** `get_latest_run` is replaced by `get_latest_dispatch`, which returns the newest run of kind `dispatch`, so the run panel never lists an evaluation's copies.
- **Langfuse:** a dispatch or an evaluation is one trace (`tracing.traced_run`), named `Swarm N=<n>` or `Evaluation N=<n>`, with the run's id as its session and its tags the run's id and kind. Each screen nests in it as `screen <id>` and adds no handler of its own (`tracing.in_a_trace`), so no call is recorded twice. Langfuse keeps a session only at a trace's root, so the per-application session `<application>-<thread>` now applies only to a screen outside a swarm: one screened alone, or a resume after a sign-off, which carries the run's tag. (Changed after Phase 5, at the student's request: the swarm is traced, with each screen nested in it.)

## Decisions for you

You asked to go ahead with the build, so it follows the recommendation on each of these. Say if you want any of them the other way; each is a small change before its phase.

1. **Replacing the queue agent.** Ed's brief removes it, and `docs/SWARM.md` now says the same, which reverses our first draft ("the queue agent stays"). I recommend following Ed: a dispatch at N=1 does the queue agent's job with no model calls of its own, so keeping both means two ways to run the queue, with one of them paying for a model to pick the next item. Say if you'd rather keep `uv run -m agent` as the queue agent.
2. **Reasoning effort: low by default, as Ed's brief and the lab.** It is cheaper and faster than today's medium, and it changes quality. The scoreboard records the effort with each evaluation, so a later evaluation at medium (with `MODEL_NAME` unset and the default changed back) can be compared directly.
3. **How many times to run each N in the comparison.** `docs/PROCESS.md` says to run each arm enough times that one run's luck can't decide it. I recommend 3 evaluations each at N = 1, 5 and 25 on the evaluation set: 225 screens, about $1–2 at low effort, and about 40 minutes, most of it at N=1. The cheaper option is one each (75 screens, under $1), with quality differences marked as one run's result.
4. **The swarm notebook.** Our first draft had a second notebook for the comparison. The Scoreboard does that job on the dashboard, so I've left the notebook out. Only `labs/week2day3_durable.ipynb` is built.
5. **Applications screened alone, from `docs/PLAN_DURABLE.md`'s Decision 1.** That decision kept a run from carrying on a screen started alone in another terminal (`uv run -m agent APP-5001`). Ed's brief says a dispatch works "every application left in progress", which would reverse it. I recommend keeping Decision 1: a dispatch carries on an application in progress only if it was in progress in a run (`run_id` set), and a solo screen that stopped is carried on by running its own command again. So a dispatch never takes over a live solo screen. The alternative is Ed's wording, with a Known limit that a dispatch can take over a solo screen running elsewhere.

## Where each rule is enforced

| Rule | Where |
|---|---|
| A run has at most N unscreened, unparked applications in progress, not counting the one being started | `start_run_screening` and `carry_on_in_run`, with the run's row locked (fix stage) |
| An application whose rate-limit retries ran out keeps its attempt and frees its slot | `park_screening`, called by the `work` node on its last attempt |
| N is from 1 to 25 | `StartDispatch` and `StartEvaluation` schemas |
| One dispatch or evaluation at a time | `start_run` (backend) and the service's own refusal |
| What a dispatch works, in what order | `GET /api/runs/{run_id}/work` |
| A copy never shows in the queue or gets carried on | every queue reader filters `copy_of IS NULL` |
| A copy can't be signed off | `sign_off_rejection` refuses a copy with 409 |
| No application is screened or released twice | `submit_screen` and `release_decision`, unchanged and idempotent |
| A failed attempt is counted; at 2 the application is left for a recruiter | `fail_screening`, unchanged |
| A rejection is released only after a sign-off, except on K4's answers | `release_decision`, unchanged |
| The summary, the measures and the cost of mistakes | `finish_run` and `backend/scoring.py`; no model writes them |
| The answer key is never read by an application operation | `answers` is read only by `backend/evaluations.py`, with the pure functions of `backend/scoring.py` (Phase 4 departure) |

## Every reader and writer of the changed rows

The `runs` table changes shape, the one-at-a-time guard widens to N, `finish_run` stops failing in-progress applications, and `applications` gains copies.

| Reader or writer | What it does now |
|---|---|
| `start_run` (now called by the service's operations through the agent client's one `start_run`) | writes kind, N, set, tiny, model, effort, status `running`; refuses while a run is running |
| `start_run_screening` / `in_progress_in` | refuses at N unscreened, unparked in-progress applications, leaving out the one being started; clears its `parked` flag |
| `park_screening` (new) | sets `parked` on an in-progress application of the run; refuses one not in progress |
| `fail_screening`, `submit_screen` | clear `parked` (a parked application is never worked, so this only matters if a later run works it) |
| `carry_on_in_run` (new) | moves an in-progress application into the run under the same check, with a step |
| `finish_run` | sets `finished`, the client retry count and the summary from the records; no longer fails in-progress applications |
| `stop_running_runs` (new) | sets every `running` run to `stopped`; the service calls it each time it accepts a start (Phase 3), and `run_dispatch` calls it before starting |
| `get_run`, `get_latest_dispatch` (in place of `get_latest_run`), `Run` schema | the new columns, the run's applications with status, cost and time, and its totals |
| `update_todos`, `to_screen`, `cap`, `started` | removed |
| `list_applications`, the queue counts, `waiting_applications`, `GET /api/runs/{run_id}/work` | filter `copy_of IS NULL` |
| `get_application` | returns copies too, with `copy_of`; never anything from `answers` |
| `sign_off_rejection` | refuses a copy |
| `record_model_call`, `record_work` (new) | write `model_calls` and `work` rows |
| `GET /api/evaluations`, `GET /api/evaluations/{run_id}` (new) | read runs of kind `evaluation`, their copies, screens, `model_calls`, `work` and `answers` |
| `db.init()` / `reseed()` / `backend/seed.py` | create the new tables and columns, and seed the labelled sets. An existing store needs a reseed: `npm run seed` on Supabase (it drops the schema, the old to-do column with it); on SQLite, delete the database file and start the backend |
| `item_scores` (new) | per-application score numbers for the service's Langfuse experiment |
| `scripts/evaluate.py` | imports `check` and `band` from `backend/scoring.py`; output unchanged |
| dashboard `QueuePage`, `RunPanel`, `ApplicationPage`, `types.ts`, new `ScoreboardPage` and `EvaluationPage` | as in Phases 3 and 5 |
| `e2e/` stand-in and specs | the stand-in records dispatch and evaluation starts with N; the to-do spec goes |

Phase 4 adds a criterion that lists every `SELECT` on `applications` and says for each whether it filters copies, and why.

## Failure paths that must not spread

One application never stops the dispatch, and a stopped dispatch is finished by the next. Each test runs a dispatch of at least three applications on stub models and fails one at the harmful moment, asserting the others finish.

- **A rate limit on one application, then success:** the `RetryPolicy` reruns it, it carries on from its last saved step as the same attempt (attempts unchanged), and it has one screen. Test.
- **A rate limit that never stops:** the third try parks the application and the `error_handler` reports it. The application stays in progress with its attempt, the others are screened, and the next dispatch carries it on. Test.
- **Any other error, once:** the attempt is counted, the same dispatch screens it again, and it ends screened. Twice: left for a recruiter. Test.
- **The `work` node's own read fails, or a bug raises:** the node returns a result with the error; the pending `Send`s still run. Test.
- **A checkpoint write fails or the pool times out mid-screen:** inside the screener, so the attempt fails, as now, and is tried once more. Test.
- **A `record_model_call` or `record_work` post fails:** the screen goes on; the record is lost and logged. Test.
- **A dispatch is killed partway:** the run stays `running` until the service restarts and marks it stopped. The next dispatch carries the in-progress applications on, as the same attempts, into its own run. Test.
- **The agent's service is down when a recruiter starts a dispatch:** the backend answers 503 with the message, and writes nothing. Test, and e2e.
- **A second start while one runs:** 409 from the service, and from the backend if it gets that far. Test.
- **A rejection waiting for a sign-off inside a dispatch:** it has a screen, so it never counts against N, and the sign-off resumes it through the service as now. In an evaluation, the copy can't be signed off and its thread is deleted at the end. Tests.

No rule here turns missing data into unclear, so there are no new bounds to state.

## Phase 1: the default model, and cost and time by run

- `agent/models.py`: `DEFAULT_EFFORT = "low"`, `MODEL_RETRIES = 3`; `effort()` returns what a run records.
- Backend: the `model_calls` and `work` tables; `record_model_call` and `record_work` (agent operations, every input required, `run_id` nullable but always sent).
- `agent/graph.py`: the `Meter` callback on both model calls in `agent`; `ScreenerContext.run_id`; posts after the node.
- `agent/screener.py`: a `record_work` span around each invoke. `agent/tracing.py`: the run tag.
- `agent/usage.py`: the retry counter (`install()`, `reset()`, `count()`).

Built as planned, with these departures:

- The two operations are `POST /api/model-calls` and `POST /api/work`. The backend also answers 404 for an unknown application or run, and sets `at` itself.
- `api.record_model_call(application_id, run_id, metered)` takes the tokens, cost and seconds as one dict, because ruff allows five arguments.
- The retry line is "Retrying request in 0.5 seconds (retry 1 of 3)": I checked the installed openai 2.x `_base_client.py`, which logs `Retrying request in %f seconds (retry %i of %s)` at INFO. The counter matches the prefix "Retrying request" and `install()` sets the logger to INFO; nothing installs it until Phase 2's dispatch calls it.
- The meter reads tokens from `token_usage` (`prompt_tokens`, `completion_tokens`), as the lab does; a missing cost counts as 0.
- A span is recorded even when its invoke raises, so a failed attempt's time counts.
- A carry-on uses the run id on the application's record, so a run's carried-on application records under its first run until Phase 2's `carry_on_in_run` moves it.
- `ScreenerContext`, `config_for`, `traced`, `try_screen` and `run_graph` take `run_id` as a required argument.

Success criteria:

- [x] A stub model whose replies carry `token_usage.cost` records one row per call, including the forced-screen call, with its run. Test.
- [x] A model call whose node then fails (the forced call raises after the tool call returned) still records the first call's cost, so failed attempts count. Test.
- [x] `record_model_call` and `record_work` refuse a body without `run_id` (it is required, and null for a screen alone). Test.
- [x] A log record "Retrying request in 0.5 seconds (retry 1 of 5)" on `openai._base_client` adds one to the retry count, with the logger at its default level beforehand. Test.
- [x] A screen that pauses for a sign-off and is resumed records two spans, and the application's time leaves out the gap. Test.
- [x] A screen alone records its calls and spans with no run. Test.
- [x] A failing `record_model_call` doesn't stop the screen. Test.
- [x] The screen's Langfuse metadata carries its session id and `langfuse_tags: [run_id]`. Test.
- [x] `npm run check` is green with `.env` moved away (checked by the orchestrator: pytest 251, 98.69% coverage; vitest 44; Playwright 9).

## Phase 2: the dispatcher in place of the queue agent

- Backend: `runs` reshaped (kind, `at_once`, set, tiny, model, effort, status, client retries, summary); `start_run_screening`'s N check; `carry_on_in_run`; `GET /api/runs/{run_id}/work`; `finish_run` writing the summary; `stop_running_runs`.
- `agent/checkpoints.py`: a saver per thread on the shared pool.
- `agent/screener.py`: `work(application_id, run_id)`; `try_screen` lets `ModelRateLimitError` and `ModelTimeoutError` through; `screen_alone` reports them as "still in progress: run the same command again".
- `agent/dispatcher.py`: the graph, the `work` node (at first a fresh context, removed after Phase 5 so the swarm's trace nests each screen; the second try, catch-all, parking on its last attempt), `RetryPolicy` and `error_handler`; `dispatch(run_id, at_once, llm)`, and `run_dispatch(at_once, llm)`, which stops running runs, starts the run, dispatches and finishes it in a `finally`: the function Phase 3's service calls.
- `agent/usage.py`: the client retry counter.
- Removed: the queue agent and everything listed above. `uv run -m agent` without an id prints its usage.
- `agent/tests/stubs.py`: a stub model keyed by application, reading the id from the thread's first message, so parallel branches each get their own script whatever order they run in.

Built as planned, with these departures:

- **Parking happens in the `work` node, not the `error_handler`** (see "Retries" above): the handler runs after the other branches, too late at N=1. The handler reports the application. The test at N=1 failed with the handler parking, and passes with the node parking.
- **Routes and names:** one `start_run` operation (`POST /api/runs`) takes the kind; `get_latest_dispatch` is `GET /api/runs/latest-dispatch`; `stop_running_runs` is `POST /api/runs/stop-running` (returns the count); `carry_on_in_run` and `park_screening` are `POST /api/runs/{run_id}/applications/{application_id}/carry-on` and `/park`; the work list is `GET /api/runs/{run_id}/work` (`get_run_work`). The agent's client has `start_dispatch_run(at_once, model, effort)` (now `api.start_run`, Phase 4), which sends the nulls.
- **`runs.set` is the column `set_name`**, since SET is an SQL keyword; the API field is still `set`. `at_once` is from 1 to 25 on `StartRun` already (the dispatch and evaluation schemas of Phase 3 and 4 can reuse `MAX_AT_ONCE`).
- **`get_run` already returns the run's applications** (status, model cost, time) **and its totals** (cost, and `seconds` from the first span's start to the last one's end), since the panel needs them; the dashboard shows only the applications and their status until Phase 3.
- **Two new step kinds**, `carry_on` and `parked`, written by the backend with the new operations, and shown by the dashboard's steps panel.
- **`finish_run`'s summary** also lists "Back in the queue" applications (waiting again after a failed attempt), so none is missing from it.
- **The SQLite engine gets the Postgres engine's pool settings** (4 connections, no overflow, 300-second wait), so the tests run the pool the product does.
- **Checkpointer:** `checkpoints.shared()` is the cached pool (or the one memory saver) and `checkpoints.checkpointer()` the per-thread saver; the service builds `shared()` at startup.
- **`work` and `dispatch` take the model** (`llm`), as the screener functions do, so the tests can pass a stub. The retry's wait is `dispatcher.INTERVAL` and `JITTER`, which the tests set small.
- **`scripts/benchmark.py`** calls `screen_application`, which now raises a rate limit or a timeout, so the benchmark stops on one instead of counting a failed attempt (in Known limits).
- **`docs/DEMO_DURABLE.md`:** the commands of the removed queue run are replaced by a screen alone, killed and run again. The docs sweep is Phase 6.
- The dashboard and the end-to-end tests changed only as far as the new `Run` shape needs: the run panel lists the latest dispatch's applications, their status, N and its summary; there is no way to start one yet; the to-do spec became a dispatch spec.

Success criteria:

- [x] A dispatch of 6 applications at N=3 screens each once, on one thread each, and never has more than 3 in progress (a stub records the peak). At N=1 they never overlap. Tests (`test_a_dispatch_screens_each_application_once_and_never_exceeds_n`, N=1 and 3: the stub's peak of simultaneous model calls equals N, and the backend's count of unscreened in-progress applications, read on every call, never passes N).
- [x] Two threads starting applications at once in a run with N=1: one gets 409. Test (`test_two_parallel_starts_at_n_1_let_only_one_through`).
- [x] Every failure path above that Phase 2 builds has its test and passes (rate limit then success, never-ending, another error once and twice, the node's own read failing, a bug in `work`, a failed park, a checkpoint write failing, each record post failing, a killed dispatch carried on into its own run with its cost, time and tag, a rejection waiting for a sign-off, a screen alone left alone). The service's two (down, a second start) are Phase 3's; the backend's 409 on a second run is tested here.
- [x] The `error_handler` runs only after the retries run out: raising three times reaches it, twice doesn't. Test (parametrized).
- [x] At N=1, with the rate-limited application first in the queue and its retries run out, it is parked and the other applications are all screened. Test.
- [x] A rate limit on a fresh start and one on a carry-on both reach the `RetryPolicy` with the attempt unchanged. Tests, one per path.
- [x] A retry at N=1 is not refused by its own count. Tests (the dispatcher's rate-limit-then-success test at N=1, and the backend's carry-on at N=1).
- [x] A start refused with 409 is not tried a second time; a failed attempt is. Tests.
- [x] With the backend's pool held by slow requests, a write waits and succeeds rather than failing at 30 seconds (a test with the pool at 1 connection and a 5-second wait, scaled down). Test (its report of the wait went with the fix stage); and both engines are built with a 300-second wait.
- [x] A screener invoked from a branch saves under the root namespace, `get_state` reads it, and a callback on the dispatcher's config sees the screener's calls nested in it. Test. (Changed after Phase 5, at the student's request: the swarm is traced, with each screen nested in it.)
- [x] Two threads get two savers on one pool on Postgres (a fake pool), and the same saver in memory. Test.
- [x] `finish_run`'s summary matches one worked out by hand for a run with every outcome. Test.
- [x] `grep -rn "queue.md\|QUEUE_TOOLS\|update_todos\|run_queue" agent backend dashboard e2e` finds nothing.
- [x] `npm run check` is green (pytest 275 at 98.67% coverage, pyright 0 errors, vitest 45, Playwright 9).

## Phase 3: starting a dispatch from the dashboard

- `agent/service.py`: `POST /api/dispatches` (202, or 409 while running) that runs `dispatcher.run_dispatch` in a background thread, which creates the run and stops any left running; the set of applications it is resuming, which the dispatcher's `list` node skips.
- `backend/agent_service.py` and `backend/main.py`: `start_dispatch` (503 if the service can't be reached, 409 relayed).
- Dashboard: on the queue page, N (a number input, 3 to start, sent as typed) and Start dispatch, with the backend's refusal, the 409 or the 503 shown; `RunPanel` shows the latest run's applications with status, cost and time, the run's model cost and time, and the summary when it finishes.
- e2e: the stand-in records each start with N; a spec starts a dispatch from the dashboard and checks the stand-in got N; a spec for the 503.

Success criteria:

- [x] The service refuses a second dispatch with 409 while one runs. Test (`agent/tests/test_service.py`).
- [x] A run left running (a kill, or a `finish_run` that failed) is marked stopped when the service accepts its next start, and that start goes ahead. Test.
- [x] An error anywhere in a dispatch clears the service's busy flag. Test.
- [x] After an evaluation, the queue page's run panel still shows the latest dispatch. Test.
- [x] The backend answers 503 with "The agent's service isn't running" when the service is down, and writes nothing. Test.
- [x] The queue page shows the backend's refusal of N outside 1 to 25. Vitest, a backend test of the 422 message, and an e2e spec against the real backend. (Rewritten: the first plan had the page refuse before sending, which repeated the backend's limit in the dashboard against `docs/CODE_STANDARDS.md` rule 8.)
- [x] The e2e specs pass: the start reaches the stand-in with N, and the panel shows a run the test plays out through the API.
- [x] Checked in a browser on stub data: the N input, the start, the 503 message, the panel's rows and totals, in light and dark. The Playwright MCP server wasn't available to the builder, so a Playwright script drove Chromium against the Vite dev server with the API stubbed, and the screenshots were read.
- [x] `npm run check` is green.

Built as planned, with these departures:

- **`stop_running_runs` is not called at startup, nor again by the service:** `run_dispatch` (Phase 2) already calls it on every accepted start, which is the review's finding 4; the service only holds the busy flag and clears it in a `finally`. The first plan line (startup) is rewritten above.
- **The service doesn't create the run itself:** it calls `run_dispatch(at_once, skip=resuming)`, which creates, works and finishes it. `dispatch`, `build` and `run_dispatch` gained `skip`, and `list_work` became a closure inside `build`, so it reads the set when the list is made.
- **The busy flag is a `threading.Lock`** (`service.running`) taken in the request and released in the dispatch thread's `finally`, with a plain `threading.Thread` rather than a `BackgroundTasks`, so the 409 test can hold a dispatch open.
- **The service's request schema is the backend's `StartDispatch`** (`backend/schemas.py`, `at_once` 1 to 25), imported rather than written twice, as the agent already imports `Screen` from there. The backend returns it as its 202 body too.
- **A failure of the service other than a 409 is a 502,** which the plan didn't list; a connection that can't be made, drops or times out is the 503.
- **The backend's 422 for N is a readable string** (`AT_ONCE_MESSAGE`, built from `MIN_AT_ONCE` and `MAX_AT_ONCE` in `backend/schemas.py`) through a handler scoped to `/api/dispatches`; the dashboard sends N as typed and shows what the backend returns, so the limit is written once.
- **After a start the page polls until a newer dispatch than the one it showed appears,** which Phase 2's polling (only while there is none, or it is running) would have missed for a finished one.
- **The e2e stand-in** records each call with its body, and has `POST /down` and `POST /up`: down drops a dispatch start's connection, which the backend reports as unreachable, without touching the dev servers.
- **The evaluation criterion** ("after an evaluation, the queue page's run panel still shows the latest dispatch") is the backend's `get_latest_dispatch` (tested in Phase 2: `test_the_latest_dispatch_is_never_an_evaluation`) plus a vitest that the page asks for no run route but that one. Evaluations themselves are Phase 4.
## Phase 4: evaluations

- Backend: the `labelled_applications` and `answers` tables, seeded from `data/applications.json`, `data/evals/decisions.json`, `data/evals/held_out_applications.json` and `data/evals/held_out_decisions.json`; `copy_of` on `applications`; `start_run` with kind `evaluation` making the copies; the copy filter on every queue reader; the copy refusal in `sign_off_rejection`; `backend/scoring.py`, with `scripts/evaluate.py` importing from it; `GET /api/evaluations` and `GET /api/evaluations/{run_id}`.
- `agent/service.py`: `POST /api/evaluations` (set, tiny, N), which dispatches the copies, deletes the threads of copies waiting for a sign-off at the end, then records the Langfuse experiment (`agent/experiments.py`).
- Backend: `GET /api/evaluations/{run_id}/item_scores`, numbers only (no field of the key), for the service's experiment.
- `backend/agent_service.py` / `backend/main.py`: `start_evaluation`.

Success criteria:

- [x] An evaluation of the tiny evaluation set on stub models leaves the queue's counts and every queue row exactly as they were. Test (`agent/tests/test_evaluation.py::test_an_evaluation_screens_copies_and_leaves_the_queue_as_it_was`, which compares the whole queue before and after; removing the filter from `list_applications` fails it, and `backend/tests/test_evaluations.py::test_a_tiny_evaluation_copies_five_applications_and_the_queue_is_untouched`).
- [x] A copy rejected with a sign-off needed counts as finished, a reject, and its thread is gone. Test (`test_a_rejection_waiting_for_a_sign_off_counts_and_its_thread_is_gone`; the approved copy's thread is kept; one thread that can't be cleared leaves the others cleared; the threads are cleared even when the dispatch fails; a failed read there leaves the finished run as it is).
- [x] `get_application` on a copy holds nothing from `answers` (no field of the key's record appears in it). Test (`test_a_copy_holds_nothing_from_the_answer_key`: no key field name, and neither the `reason` nor the `tests` text of any key, in the copy's page or the queue list).
- [x] A sign-off on a copy is refused with 409. Test.
- [x] The measures for a hand-built evaluation (one of each mistake, one undecided, set times and costs) match the figures worked out by hand: decision accuracy 2/5, accuracy 1/5, the cost of mistakes $2,190, straight-through 3/5, cost $0.155 and $0.031 each, `seconds` 60, the slowest 50 and the average 28. Test (`test_the_measures_match_a_hand_built_evaluation`), and a row test for the recruiter's decision beside the agent's and the misses.
- [x] A stopped evaluation shows as stopped, and the next dispatch doesn't touch its copies. Tests (`test_a_stopped_evaluation_shows_stopped_and_the_next_one_leaves_it_alone`; `test_a_dispatch_leaves_a_stopped_evaluations_copies_alone`, a copy left in progress by a stopped evaluation with a real dispatch after it; a dispatch's work list never lists a copy).
- [x] Picking the tiny set reads only `labelled_applications`: a test with `answers` empty still starts a tiny evaluation of 5.
- [x] Each evaluation reports its failed attempts, parked applications, and forced and checked screens (each accepted screen counted once, by its last `submit_screen` call), matching a hand-built run. Test (`test_counts_of_failed_parked_forced_and_checked_screens`: a refused forced call before an accepted checked one, and a failed attempt with a forced call, are not counted twice or at all).
- [x] A dispatch doesn't carry on an application in progress with no run (a screen alone), per decision 5. Tests (Phase 2's `test_a_screen_alone_in_progress_is_not_carried_on_by_a_dispatch` and the backend's work-list test).
- [x] Every `SELECT` on `applications` is listed here with whether it filters copies, and why. See "Every SELECT on `applications`" below.
- [x] `uv run -m scripts.evaluate` prints the same as before. Test (`scripts/test_evaluate.py`, which now imports `check` and `band` from `backend/scoring.py`, is unchanged apart from that import).
- [x] With a fake Langfuse client, an evaluation records one experiment on its set's dataset, one item per application with the five item scores, and the run-level measures and retry counts; the dataset items and the experiment hold no field of the answer key; a raising client leaves the evaluation finished. Tests (`agent/tests/test_experiments.py`).
- [x] With no Langfuse keys, no experiment is recorded and nothing fails. Test.
- [x] `npm run check` is green (see the hand-over).

Built as planned, with these departures:

- **`start_evaluation_run` is `start_run` with kind `evaluation`:** one operation (`POST /api/runs`) makes the run and its copies, so the agent's client has `start_evaluation_run(set, tiny, at_once, model, effort)` beside `start_dispatch_run`. `StartRun` now refuses an evaluation without a set and `tiny`, a dispatch with either, and a set other than `evaluation` or `held_out` (422). The copy's `run_id` is its evaluation's from the moment it is made, which is how an evaluation's work list, its run panel and its scoring find its copies; a copy's `copy_of` is the original id.
- **The answer key is read in `backend/evaluations.py`, not `scoring.py`:** `scoring.py` stays pure functions (`check`, `band`, `mistake_cost` and the rubric's arithmetic) and `evaluations.py` holds the SQL on `answers`, the copies and the measures. `backend/tests/test_queue.py` now checks that `data/evals` is named only in `backend/db.py` and `answers` read only in `backend/evaluations.py` (the old test forbade the name everywhere, which seeding needs to break). `docs/CODE_STANDARDS.md` rule 9 says the same.
- **`uv run -m scripts.evaluate`, not `uv run scripts/evaluate.py`:** the script now imports from `backend`, which a script path run doesn't find; the module form is what `scripts/benchmark.py` uses. `docs/STATUS.md`'s commands say so; the older dated lines in it and in earlier plans keep the old command as history.
- **The dispatcher's work list for an evaluation** is `get_run_work` on a run of kind `evaluation`: that run's own copies that are waiting or in progress, so no queue application is listed and a stopped evaluation's copies are never listed again. A dispatch's list adds `copy_of IS NULL`.
- **`run_evaluation(set, tiny, at_once)` is in `agent/dispatcher.py`** beside `run_dispatch`, sharing `finished_run`, and clears the waiting threads in a `finally` after the run is finished, `forget_waiting_threads`, which never raises; the service then records the experiment. `dispatcher.checkpoints` is the module the tests replace (the importing module's name), never `checkpoints.checkpointer` itself.
- **The service's busy lock is shared:** `start_in_background` takes it for both starts; the 409 message is "A dispatch or an evaluation is already running". The backend's `ask` is one function for both starts in `backend/agent_service.py`. The 422 handler for N covers `/api/dispatches` and `/api/evaluations` when the error is about `at_once` (a bad set keeps FastAPI's detail), so the limit is still written once.
- **`submit_screen` refuses a copy whose evaluation isn't `running`** (409), the one guard every path meets, including `uv run -m agent <copy id>` on a copy a stopped evaluation left in progress, which calls no start or carry-on operation. A copy screened inside its running evaluation, and an idempotent repeat of its accepted screen, are unaffected.
- **One client function:** `api.start_run(kind, at_once, model, effort, labelled=(set, tiny))` in place of `start_dispatch_run` and `start_evaluation_run` (the backend has one operation, `start_run`; ruff allows five arguments, so the set and tiny travel as one pair).
- **Renamed so no two functions of different jobs share a name:** `evaluations.score_row` (not `row_for`, which is `main.row_for`), `evaluations.score_evaluation` (not `score`), `experiments.record_experiment` (not `record`, which is `graph.record`).
- **Cost and time are owned once:** `db.cost_by_application`, `db.work_spans`, `db.seconds_by_application` and `db.elapsed` serve `run_out` and the scoreboard; `evaluations.score_evaluation` takes the `Run` it is given and reads its `cost`, `seconds` and each application's cost from it, so nothing is recomputed.
- **`forced` and `checked` count screens, not calls:** for each copy with a screen, the last `submit_screen` step on it says whether that screen was forced or checked; refused calls, failed attempts and unscreened copies don't count.
- **The backend keeps a copy in its evaluation (rule 8), not only the filtered lists:** `start_screening` refuses a copy (409); `start_run_screening` and `carry_on_in_run` refuse a copy whose `run_id` is not this run and a queue application in an evaluation run (`require_belongs`). The old test that started a queue application inside an evaluation run now starts a copy.
- **The averages:** `seconds_per_application` and `slowest` are over the copies that have work spans; a copy never worked has no time, not zero. `accuracy` counts an undecided application as wrong (as `evaluate.py` does: no screen), while `decision_accuracy` counts it as a hold, as the brief says.
- **The experiment's items** are upserted by id (the original application id) only when the dataset lacks them, and the experiment runs on this evaluation's items, so a tiny run after a whole one doesn't ask for copies it doesn't have. Langfuse's evaluators log their own errors rather than raise, so a broken score is lost, not fatal.

### Every `SELECT` on `applications`

| Query | Filters copies? | Why |
|---|---|---|
| `row_for` (`SELECT *` by id) | no | an id lookup: a copy's page, its screening input, steps, screen, release and the agent's calls all name a copy on purpose; `sign_off_rejection` refuses it |
| `list_applications` (the queue) | yes, `copy_of IS NULL` | the queue never shows a copy |
| `in_progress_in` (the run's slots) | no | scoped by `run_id`: a dispatch has no copies and an evaluation's slots are its own copies |
| `run_out` members | no | scoped by `run_id`: an evaluation's panel lists its copies |
| `run_summary` | no | scoped by `run_id`, as above |
| `get_run_work`, a dispatch | yes | a dispatch never lists a copy, whichever run a copy is in |
| `get_run_work`, an evaluation | by design | only `copy_of IS NOT NULL` with that run's id, waiting or in progress |
| `evaluations.copy_set` (reads `labelled_applications`, inserts) | n/a | makes the copies |
| `evaluations.copies_of`, the route count | no | scoped by `run_id` and `copy_of IS NOT NULL`: the evaluation's own |
| `db.seed`'s `SELECT 1 FROM applications` | no | only asks whether the store was seeded; copies never exist without the queue |
| `api.list_applications` and `waiting_applications` (the agent's client) | yes, through the endpoint | the agent sees the queue only |
| the writes (`UPDATE ... WHERE application_id = :id`) | no | by id, from a screen, a sign-off or a release the caller names |

## Phase 5: the scoreboard

- Dashboard: `#/scoreboard`, a `ScoreboardPage` with the start form (set, whole or tiny, N) and the evaluations newest first with every measure; `#/scoreboard/<run_id>`, an `EvaluationPage` with each application's recruiter decision beside the agent's, the misses marked, cost and time, each linked to its page. A copy's `ApplicationPage` has no sign-off form. A Scoreboard link in the header.
- e2e: a spec starts an evaluation from the page and checks the stand-in got the set, tiny and N; a spec plays an evaluation out through the API and checks the scoreboard and the evaluation page show its measures.

Success criteria:

- [x] Vitest for both pages, including the misses marking and a stopped evaluation, the start form's messages (422, 409, 503, N sent as typed), polling, and the copy's page without a sign-off form (`ScoreboardPage.test.tsx`, `EvaluationPage.test.tsx`, `StartEvaluationForm.test.tsx`, `ApplicationPage.test.tsx`, `App.test.tsx`).
- [x] The e2e specs pass (`e2e/evaluation.spec.ts`: the start reaches the stand-in with set, tiny and N; an evaluation played out through the API shows its measures on the scoreboard and its page, and each copy links to its page).
- [x] Checked in a browser on stub data, in light and dark, with the brand's look (`docs/BRAND.md`). The Playwright MCP server wasn't available to the builder, so a throwaway Playwright script drove Chromium against the Vite dev server with the API stubbed, and the screenshots were read.
- [x] `npm run check` is green.

Built as planned, with these departures:

- **Review fixes:** `usePoll.ts` (the 2-second interval, used by the queue, scoreboard, evaluation and application pages) and `useStartedAfter.ts` (wait for a run newer than the one shown at a start) hold the polling once. After an accepted start that never creates a run, the page gives up after 30 seconds (15 polls), stops polling and says "The dispatch hasn't appeared yet; see the agent's log." (queue) or "The evaluation hasn't appeared yet; see the agent's log." (scoreboard); fake-timer tests on both pages. The measure labels say what the backend counts (undecided counts as hold; first start to last finish; all copies; worked). A missed row is tinted rose, not amber, which the brand gives to hold. The evaluation page's polling has a test, and the scoreboard's order test serves 4 then 9 so a client re-sort fails.
- **`useStart.ts`** holds the start request's error and sending state, which `StartDispatchForm` and `StartEvaluationForm` share (rule 10: written once).
- **`EvaluationFacts`** shows an evaluation's run facts and measures on both pages, so the scoreboard's list and the evaluation page can't drift apart.
- **The scoreboard polls** while any evaluation is running, or after a start until a newer evaluation than the one first shown appears (for 30 seconds at most), as the queue page does.
- **No limit in the dashboard:** Size is a choice of whole or tiny with no count, and N is sent as typed.
- **A miss is marked twice,** by a rose-tinted row and by the names of the checks missed ("Decision, Score band", "No screen"), so colour isn't the only signal.
- **`playAgent` in `e2e/api.ts`** takes an optional run id so it can start a copy inside its evaluation (a copy can't be started outside one).

## Fix stage: the write lock

Evaluations 3 (N=25) and 4 (N=5) took about the same time, 214 and 253 seconds. Each application spent about 14 seconds in the model at both N, but 30 seconds outside it at N=5 and 178 at N=25. `GET /api/stats/waits` showed 2,251 writes waiting 1,093 seconds in all for the write lock. Every write, the ~45 per application included, takes one `pg_advisory_xact_lock` for the whole database and holds it for a transaction's round trips to Supabase, so writes go one at a time, about 5 a second, whatever N is. The lock came from the harness build, where SQLite's `BEGIN IMMEDIATE` closed a race in the cap check, and the durable build carried it to Postgres unchanged. Rule 13 in `docs/CODE_STANDARDS.md` is rewritten to say what replaces it.

What replaces it, on Postgres:

- **Appends take no lock.** `record_step`, `record_model_call` and `record_work` only add rows, after reading that the application (and run) exist. Two of them never clash.
- **One application: Postgres's own row lock.** Postgres takes a row lock only on rows it writes. A check is a read, and in this code it's a separate statement from the write: `require_status(row_for(...), "waiting")`, then `UPDATE`. Two starts can both read `waiting` before either writes, so this does need something added. The smallest addition is `FOR UPDATE` on that read, which is the same row lock Postgres takes for an `UPDATE`, taken before the check. A second request on the same application waits for the first to commit, then reads its result and is refused. Different applications never wait for each other. A new `locked_row(conn, application_id)` does the read: `row_for`'s query with `FOR UPDATE` on Postgres and as it is on SQLite. It's used by every write that checks an application's state first:
  - `start_screening`
  - `start_run_screening`
  - `carry_on_in_run`
  - `park_screening`
  - `fail_screening`
  - `calculate_months`
  - `submit_screen`
  - `sign_off_rejection`
  - `release_decision`
  
  The appends keep `row_for`.
- **The run's status and the N check: a lock on the run's row.** `require_room` counts the run's busy applications, across many rows, so a row lock on one application doesn't cover it. `running_run` runs `SELECT 1 FROM runs WHERE run_id = :id FOR UPDATE` on Postgres before it reads the run's status, so the run can't finish or stop between the check and the write, and the starts of one run count one at a time. Only that run's starts, carry-ons, parks and its finish queue on it; other runs never wait. `submit_screen` on a copy takes the run's row `FOR SHARE` before reading the evaluation's status, so screens don't wait for each other, only for the finish. Locks are always taken application first, then run (`start_run_screening`, `carry_on_in_run`, `park_screening`, `submit_screen`). `finish_run` and `stop_running_runs` lock only the run, and nothing takes an application after a run, so they can't deadlock. (Changed after review: at first only `require_room` locked the run, after `running_run` had read its status unlocked, and `finish_run` locked nothing.)
- **Starting a run keeps a lock of its own.** `start_run` checks "no run is running" and sets `number` to the highest plus one. There's no run row yet to lock, so it keeps `pg_advisory_xact_lock`, in `start_run` alone. That's one write per run. `stop_running_runs` is one `UPDATE … WHERE status = 'running'`, which locks each row it changes, so it needs nothing more. `finish_run` checks the run is running, reads its applications for the summary, then updates it, so it takes the run's lock first, through `running_run`.
- **SQLite, in the tests, is unchanged:** `BEGIN IMMEDIATE` on every write. SQLite has no row locks.

Files:

- `backend/db.py`: `connection()` drops the advisory lock and the wait timing; `waits`, `Waits` and `WRITE_LOCK` go, with `GET /api/stats/waits` and its test. The scoreboard's model and work seconds now show the waiting.
- `backend/main.py`: `locked_row`, the nine writes above, `running_run`'s run lock (and the shared one in `submit_screen` for a copy), and the advisory lock in `start_run`.
- Docs: STATUS (the store, the run's limit, Known limits), TECH_STACK if it names the lock, and lines 26–32 and 61 of this plan.

What the tests can and can't show: they run on SQLite, where `BEGIN IMMEDIATE` still makes every write go one at a time. So the existing race tests (`test_a_start_alone_and_a_start_in_a_run_never_both_win` and the N tests) keep proving the checks themselves, but not the Postgres locks. Those are checked live, against Supabase, with no model calls and no credits.

Success criteria:

- [x] `npm run check` is green with `.env` moved out of the way (pytest 369 at 99%, vitest 81, Playwright 15).
- [x] Tests that the helpers send `FOR UPDATE` (or `FOR SHARE`) on Postgres and nothing on SQLite, through a recording connection, and that every write that checks an application calls `locked_row`, each write in a run then `lock_run`, `finish_run` only `lock_run`, and appends neither, through a spy on the helpers (`backend/tests/test_locks.py`). Changing `submit_screen` back to `row_for` fails it.
- [ ] Live, on Supabase, with no model calls:
  - two starts of one waiting application sent together answer one 200 and one 409;
  - N+1 starts in a run at N, sent together, answer N 200s and one 409;
  - two `start_run`s sent together answer one 200 and one 409.
- [ ] Live, one evaluation at N=5 and one at N=25 (about $0.05 each, with the student's go-ahead):
  - the model's seconds per application stay about the same;
  - the seconds outside the model fall at both N;
  - N=25 finishes clearly sooner than N=5.
  
  Each step will still wait on the 4 connections in the backend's and the checkpoints' pools; Ed's build measured 0.37 seconds a step at N=25 with the same pools.

## Phase 6: the durable notebook, the live runs and the docs

`labs/week2day3_durable.ipynb`, in the course lab's style: connect (backend, Supabase, Langfuse); draw the screener graph; screen applications alone in queue order until one is waiting for a sign-off (at most 6 tries, `MAX_TRIES`); show its paused thread; sign it off as REC-01 through the API and poll until released; list its checkpoints with `get_state_history` and from Supabase with SQL (count and size); find its Langfuse session's traces from both sides of the sign-off.

The live runs, each with your go-ahead on cost first, after one `npm run seed`:

- [ ] `ruff` passes on the notebook, and it runs top to bottom on Supabase (about 6 screens at most).
- [ ] A dispatch at N=3, killed partway on port 8100 (`lsof -ti tcp:8100 | xargs kill -9`), then `npm run dev` again: a dispatch at N=25 carries on the in-progress applications as the same attempts and works the rest 25 at once, by their start times; the run takes well under the sum of its applications' times; applications worked from the start take about as long as at N=3, or the plan says where the time went; a sign-off still releases within 5 seconds; no application fails for want of a connection; `pg_stat_activity` shows at most 12 connections for user postgres during it; the seconds outside the model per application at N=25, against N=5, are recorded in `docs/STATUS.md` (`GET /api/stats/waits` went with the fix stage).
- [ ] Evaluations of the evaluation set at N = 1, 5 and 25 (as many times each as decision 3 says), and one of the held-out tiny set at N=5, are on the scoreboard with every measure; the queue page's counts are the same before and after.
- [ ] Through Langfuse's API, the N=25 dispatch's applications are found together by its tag, and each live evaluation is an experiment on its dataset with its item and run scores, retries included.
- [ ] `docs/STATUS.md` records the comparison as a table (decision accuracy, accuracy, cost of mistakes, straight-through, model cost, `seconds`, slowest, seconds per application, client retries, failed attempts, parked, forced and checked screens, at each N), names the applications behind each difference from the per-application misses, gives the effort and the cost's source, and answers "one screener 25 times, or 25 screeners once?".
- [ ] `docs/SPEC.md` (its sections on working the queue and what the team sees; Rules untouched), `docs/TECH_STACK.md`, `docs/PROCESS.md` (these runs replace the five-application cap), `docs/CODE_STANDARDS.md` (the dispatcher as a fifth part; a graph invoked from another graph's node keeps its own thread and checkpointer, and inherits the parent's callbacks only when the parent's trace should hold it) and `docs/STATUS.md` describe the product as it is. `grep -rn "one at a time" docs/` finds no line that is now wrong. Known limits: a span cut by a kill is lost; the client retry count includes sign-off resumes running at the same time; a dispatch carries on every in-progress application, including one screened alone in another terminal.
- [ ] `npm run check` is green with `.env` moved away.
