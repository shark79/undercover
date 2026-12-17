The screening pilot (`docs/PLAN.md`), the harness (`docs/PLAN_HARNESS.md`), the months tool (`docs/PLAN_MONTHS.md`) and durable state (`docs/PLAN_DURABLE.md`, all six phases, 2026-12-16) are built. `docs/DEMO_DURABLE.md` is the guide to trying the durable build by hand. The swarm and the scoreboard (`docs/SWARM.md`, planned in `docs/PLAN_SWARM.md` and revised after the plan review in `docs/reviews/SWARM_PLAN.md`) are being built; Phase 1 (the default model at low effort, and cost and time by run) has landed, and the rest of this file describes the product before the later phases.

- `backend/`: FastAPI on port 8100. Its store (`backend/db.py`, SQLAlchemy Core) is Supabase's Postgres when `DATABASE_URL` is set (`npm run dev` passes the repo's `.env`), with every table in the `resumescreener` schema and at most 4 connections; otherwise SQLite (`backend/resumescreener.db`, or the path in `RESUMESCREENER_DB`), as in the tests and the end-to-end tests. The same SQL runs on both. It is seeded from `data/` the first time it starts. `npm run seed` resets the queue on Supabase (stop `npm run dev` first: the agent's saved threads go too), and `uv run -m backend.seed` resets the SQLite file. Starting the backend leaves work in progress and unfinished runs as they are, for the agent to carry on. Every request that writes runs in one transaction that takes the write lock first (`BEGIN IMMEDIATE` on SQLite, `pg_advisory_xact_lock` on Postgres), so each check-then-write is atomic; read-only requests take no lock and read one moment. The swarm's new tables (`model_calls`, `work`) are created the next time the backend starts, so an existing store needs no reset for Phase 1; a later swarm phase reshapes `runs`, which does (`npm run seed` on Supabase with `npm run dev` stopped, or `uv run -m backend.seed` for SQLite). A store made before durable phase 3 (2026-12-16), SQLite or Supabase, has no `applications.thread_id` (and a SQLite file before phase 2 no `runs.number`): reseed it, with `npm run seed` for Supabase (with `npm run dev` stopped) or `uv run -m backend.seed` for SQLite.
  - Screening: `start_screening` (alone, outside any run), `start_run_screening` (in a run), `submit_screen` (the backend computes the score and whether sign-off is needed), `fail_screening` (the first failure puts an application back to `waiting`, the second leaves it `left_for_recruiter`), and the agent's steps.
  - Runs: `start_run` (one at a time, `cap` at least 1), `update_todos`, `finish_run`, `get_run` and `get_latest_run`. The backend owns the run's rules: `start_run_screening` refuses a second application while one with no screen is in progress (a screened one waiting for its release never blocks the run), and a new application past the cap; `update_todos` refuses more applications than the cap, an unknown id, or `left_for_recruiter` for an application that has not failed twice; `finish_run` fails this run's unscreened in-progress applications and nothing else; a screened one is left for its release. A run lists the applications it `started` and those it should still screen (`to_screen`: retries first, then new ones within the cap).
  - The rules: K4 is worked out from SQ1 and SQ2, and a screen that disagrees, or a non-hold with a blank answer, is refused. K1 and K2 are counted by `count_months` (`backend/months.py`, rubric section 3) through `calculate_months`, from the roles the screener labels, and stored on the application (`months`, the latest count standing); a screen with no count, or whose K1 or K2 differs from it, is refused. A role with no end runs at most to the application date; a role with no start leaves a knock-out its sure months don't reach unclear, so a hold. A knock-out is unclear only when the known bounds allow both a pass and a fail. Counting needs the application in progress, and a failed attempt's count is deleted, so each attempt counts afresh. A rejection needs a recruiter's sign-off unless the answers fail K4. Release is refused until then and for a hold; a second release returns the application (see below). A screen with an unclear knock-out must be a hold, and an approve must meet the rubric's bar.
  - Statuses and the release: an approve, or a rejection on K4's answers, stays `in_progress` from its screen until it is released; a rejection that needs a sign-off is `waiting_for_sign_off`, and `in_progress` again after the sign-off until it is released; `decided` means released, or a hold. `release_decision` releases once, and only a screened approve or reject that is final (signed off where it needs it); a repeat returns the application, and the backend writes the `release` step itself. A repeated screen returns the application and a different one is refused; a screened application's count can only be repeated, and it can never be failed. Every application returns its `run_id` and `thread_id`.
  - The sign-off (`sign_off_rejection`) records the recruiter, with their name, and the time. Once it is saved, a background task asks the agent's service (`RESUMESCREENER_AGENT`, default `http://127.0.0.1:8102`) to pick the application up, through `backend/agent_service.py`, the one place the backend talks to the agent. If the agent can't be reached, the sign-off stands and a step says the agent's next run picks it up.
  - Sections of the rubric and the job description at `/api/sections/{id}` (such as `rubric-3`), and the agents' instructions from `backend/instructions/` (`queue.md`, `screen.md`), read only.
- `agent/`: the queue agent on `create_agent`, and the screener as a hand-written LangGraph graph (`agent/graph.py`), split into harness and tools.
  - `agent/api.py` is the only backend client: one function per operation, returning data and raising `Refused` on a refusal (the text of a non-JSON error body if there is no detail).
  - `agent/tools.py` holds all nine tools, module-level, taking run state through `context_schema` and `runtime: ToolRuntime[...]` (`ScreenerContext`, `QueueContext`). The tools check no rules: the backend refuses what breaks one.
  - `agent/feedback.py` is the one place a refusal or a malformed call becomes text for the model, with a correct example: the queue agent's middleware, and the wrapper of the screener's tools node. The screener's attempt ends on the same failure twice, read from the saved state, so a restart between the two still counts; the queue agent gets the same feedback without that stop.
  - The queue agent (`agent/main.py`, `run_queue`): tools `list_waiting_applications`, `write_todos` and `screen_application`; its first message names the cap. Before anything else, a run carries on what was left in progress (`carry_on_stopped`): the in-progress applications of a run that stopped (by their `run_id`), and every screened application not yet released; then it finishes the stopped run with "The run stopped before it finished; the next run carried on its applications." and starts its own. After the queue agent finishes, the harness sends it anything in the run's `to_screen`. On an error it finishes the run with "The run stopped: …", and the backend fails that run's unscreened in-progress application. A kill leaves the run unfinished and its application in progress, for the next run. Ctrl-C leaves the run unfinished too, but the screen it was on runs to its end, since the screener runs on the queue agent's tool thread. It never starts or carries on the model's work on an application screened alone in another terminal; it only releases one that is already screened.
  - The screener's graph (`agent/graph.py`): its state is the messages and the application id; its nodes are `agent` (the model, with the screen forced where the server can), `tools` (LangGraph's `ToolNode` with the feedback wrapper, recording each result as a step), `route` (reads the application's status once a screen is accepted: `waiting_for_sign_off` goes to `sign_off`, `in_progress` to `release`, a hold ends), `sign_off` (`interrupt()` unless the sign-off is already saved) and `release` (`release_decision`; the backend writes the step). The graph applies no rule: the backend's status sends it. Each step is saved by the checkpointer (`agent/checkpoints.py`) with `durability="sync"`: on Supabase a `PostgresSaver` on a pool of at most 4 connections in the `resumescreener` schema, otherwise memory, for one process (as in the tests, each with its own).
  - The screener (`agent/screener.py`, `screen_application`): a fresh thread per attempt, with six tools (`get_screening_input`, `get_candidate_history`, `read_sections`, `calculate_months`, `calculate_score`, `submit_screen`) and a step limit of 60 for each invoke. The model's part ends when `submit_screen` is accepted. If the graph pauses for a sign-off that has landed meanwhile, the screener resumes it at once. Ctrl-C or a kill leaves the application in progress with its thread, attempt and count; an error fails the attempt, and the next one starts on a new thread. Three guards keep any failure from reaching the queue agent: around the start, around the agent's work, and around settling the outcome. Settling is one atomic call made first (fail the attempt if still in progress; the backend refuses with 409 one that is no longer in progress or is already screened, and the record is read), tried twice, so an application is not left in progress to block its run. The report line is built from the backend's record; if settling fails twice it says the outcome could not be recorded. Each section read is recorded as a `read` step.
  - Carrying on (`carry_on`, from a run or `uv run -m agent <id>`): it reads the application first. Not in progress: left alone. Screened: a thread paused at a saved sign-off is resumed, otherwise it is released directly, with no model call. Unscreened: the saved thread is invoked again from its last step, or started on the same thread if it has no checkpoint yet, or settled with no screen if it ended. An error or an end with no screen settles the attempt as `screen_application` does.
  - The agent's service (`agent/service.py`, `uv run -m agent.service`, the address in `RESUMESCREENER_AGENT`, default port 8102): `resume_application` answers 202, and builds its checkpointer once at startup, and in the background resumes the thread only if it is paused at its interrupt with a sign-off saved; anything else is left alone, and a running graph reaches the sign-off itself.
  - `agent/forced.py` produces the screen with the server forcing its schema where it can; the step says `submit_screen (forced)` or `submit_screen (checked)`. If OpenRouter's models list can't be fetched, the screen is checked, not failed.
  - Cost and time by run (swarm Phase 1): the graph's `agent` node meters both of its model calls (the tool call and the forced-screen call) with a `Meter` callback, and after the node, even if the node failed, posts one `record_model_call` per call (tokens, OpenRouter's `cost`, seconds) to the `model_calls` table. `screener.run_graph` posts a `record_work` span (started, finished) around each graph invoke into the `work` table, so a wait for a sign-off is left out. Both carry the run id, or null for a screen alone, and a failing post is logged and never stops the screen. The backend operations are `record_model_call` (`POST /api/model-calls`) and `record_work` (`POST /api/work`); every input is required (`run_id` may be null), and an unknown application or run is a 404. `agent/usage.py` counts the OpenAI client's "Retrying request" log lines (`install()`, `reset()`, `count()`); nothing installs it until the dispatcher. Nothing reads the two tables yet.
  - Tracing (`agent/tracing.py`): with `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` set, each screen is traced in Langfuse, in the session `<application id>-<thread id>`, named `screen <application id>`. A screen in a run also carries the Langfuse tag `<run id>` (`langfuse_tags`). Without both keys nothing is traced, and a tracing failure never stops a screen.
  - `.env` is loaded only where the agent starts (`agent/__main__.py`, `agent/service.py`, `scripts/benchmark.py`), never on import. The benchmark drops `DATABASE_URL`, so it keeps its own SQLite database. In tests an autouse fixture (`conftest.py`) removes `DATABASE_URL`, the Langfuse keys and the model keys, and another (`agent_calls`) records the backend's calls to the agent's service in place of sending them, so no test reaches Supabase, Langfuse, a model or the agent's service.
  - The model (`agent/models.py`): `openai/gpt-6-luna` at low reasoning effort by default (medium until the swarm build, 2026-12-16), or `MODEL_NAME` (then no effort is set, and `models.effort()` returns "none"), with a 120-second read timeout and 3 retries (`MODEL_RETRIES`). `MODEL_BASE_URL` (and `MODEL_API_KEY`) point the agent at any OpenAI-compatible server, such as Ollama or vLLM. The OpenRouter key only ever goes to OpenRouter.
- `dashboard/`: React, Vite and TypeScript on port 5273, with hash navigation. `api.ts` holds every fetch.
  - The queue page: the run panel (the current run's to-do list in the brand's colors and, once finished, its summary, polled every 2 seconds while the run is unfinished), counts by status including "Left for a recruiter", and a row per application id.
  - The application page: answers, resume, cover letter, links, earlier applications, the screen, where it stands after a failure ("Back in the queue (attempt 1 of 2)" or "Left for a recruiter after 2 failed attempts", the limit coming from the backend's `max_attempts`), the months counted for K1 and K2 with each role's line, so a recruiter can check the labels, the steps (each section read shown as "Read", failed attempts in Rose), sign-off, and the release: when it was released and who signed it off, or that the agent releases it next. There is no Release button: the agent releases.
  - `#/instructions` shows both sets of instructions, read only. The Vite proxy target is `BACKEND_PORT` (default 8100).
- `e2e/`: Playwright tests on their own backend (port 8110, database `e2e/test-results/e2e.db`, deleted at the start of each run) and dashboard (port 5283), so they never touch the dev servers or the real database. A stand-in for the agent's service on port 8112 (`e2e/agent-stand-in.ts`) records the backend's calls, so a sign-off in the tests never reaches the service `npm run dev` starts.
- `scripts/evaluate.py`: compares the stored screens with the recruiters' answer key in `data/evals/decisions.json` (decision, knock-outs, C1 and C3 within one point, score band; a check with no expected value is skipped). `--tiny` limits it to the 5 tiny cases. Needs the backend running.
- `scripts/benchmark.py`: screens the queue through `screen_application` with one model, on its own fresh database, and counts malformed calls and input tokens per application.

## Durable live checks (2026-12-16, GPT-6 Luna on OpenRouter, Supabase)

Each reseeded first. About $0.10 in all.

- `uv run -m agent --cap 5`: five applications in about 3 minutes, all approved and released; the run finished and 20 stayed waiting. None was a rejection, so the next were screened alone in queue order: APP-5006 to APP-5008 approved, APP-5009 and APP-5010 rejected on K4 and released at once, and APP-5011 rejected on K1 and waiting for sign-off, its thread paused at `sign_off` with one interrupt in Supabase.
- Signed off on the dashboard through the Playwright MCP server as REC-01: "In progress" and "The agent releases it next" at once, then "Released" with "Signed off by REC-01 Avery Chen" within 5 seconds (signed off 20:46:33, released 20:46:37 by the agent's service, whose log shows the 202 and the released line).
- Langfuse: the session `APP-5011-<thread>` has two traces, the screen at 20:45:47 (before the sign-off) and the resume at 20:46:36 (after).
- During the run, `pg_stat_activity` showed 10 connections whose user is postgres (the backend, the service and the CLI), within 12.
- Reseeded, `uv run -m agent --cap 2` was killed with `kill -9` after APP-5001's first steps: APP-5001 stayed in progress (attempt 0), the run unfinished, and its thread saved with `tools` next. The next `uv run -m agent --cap 2` carried APP-5001 on with the same thread (one `start` step, no error, attempts 0, one `submit_screen`, one release), finished the killed run with "The run stopped before it finished; the next run carried on its applications.", then screened APP-5002 and APP-5003 in its own run. The tools step the kill interrupted ran again, so its read steps show twice.

## Durable checks by hand (2026-12-16, the student, following `docs/DEMO_DURABLE.md`)

- The sign-off: a rejection waiting for sign-off can only be signed off, by choosing a recruiter; there is no way to overturn the agent's decision. That is the brief's scope ("overturning a rejection comes later").
- A kill mid-run (`kill -9`), then `npm run dev` and `uv run -m agent --cap 2` again: the run carried APP-5019 on from where it stopped, not from the start. In Supabase, APP-5019 and APP-5020 each have one `start` step, no `error` step, attempts 0 and one screen (both holds, so nothing released), with 13 and 11 checkpoints on their threads.
- `uv run -m agent` with the backend down fails with a raw `httpx.ConnectError` traceback; start `npm run dev` first.
- Stopping processes by a broad pattern (`pkill -f "agent"`) also hits unrelated processes; the guide's `pkill -9 -f "agent --cap 2"` keeps to the run.

## Week 2 Day 1 lab: the months tool (2026-12-13, rerun with 5 runs on 2026-12-14)

`labs/week2day1.ipynb` screens the 25 harder applications (`data/evals/harder/`) on GPT-6 Luna at medium effort, traced in Langfuse (dataset `harder-applications`), in two experiments run 5 times each: the screener counting K1 and K2 months itself, and with `calculate_months` (then `labs/week2day1_months.py`, now `backend/months.py` in the product). Both read rubric 2026.4's counting rule. Scores average the 5 runs, with the spread across runs, and a table counts each application's misses over the runs. Cost of mistakes uses the agreed matrix (wrongful reject $2,000, wrongful approve $150, needless hold $40). About $0.45 in all, after a tiny run of the whole path. 248 of 250 screens were recorded; APP-5223 (baseline) and APP-5221 (tool) ended once each without a screen and are scored as holds. The one-page write-up is `WEEK2DAY1.md`.

| | Decision accuracy | Accuracy | Months accuracy | Precision | Recall | Kappa | Cost of mistakes a run | Straight-through | Model cost a run |
|---|---|---|---|---|---|---|---|---|---|
| Baseline | 0.944 ± 0.046 | 0.800 | 0.784 ± 0.078 | 0.957 | 0.938 | 0.909 | $514 ($0 to $2,040) | 0.744 | $0.039 |
| Months tool | 0.936 ± 0.036 | 0.800 | 0.856 ± 0.046 | 0.907 | 0.985 | 0.892 | $610 ($150 to $2,000) | 0.776 | $0.044 |

- **The months gain is the years-only dates:** months misses fell from 27 to 18, and APP-5204 (baseline miscounted 4 of 5 runs, held 3 times) and APP-5222 (baseline missed 5 of 5) account for all 9. Elsewhere the tool removed 8 scattered counting misses and added 7 labelling misses.
- **Decisions are a tie:** 7 wrong of 125 against 8. The 2-run result (4 against 1) did not hold up over 5 runs. About half the wrong decisions are judgement (APP-5217's C3, the reapplication rule on APP-5210 and APP-5219, the baseline's APP-5220 approve with the months right).
- **The tool moves mistakes from arithmetic to labelling:** APP-5220's part-time AI role counted in full (K2 30, not 18) and approved twice; APP-5213's roles came to K2 11, not 16, the tool's one $2,000 reject.
- **Cost of mistakes can't separate them:** each arm has one $2,000 reject, so a run swings from about $0 to $2,000 ($114 against $210 without them). Both no-screen items were holds in the key, so they score as correct decisions, once in each arm. Model cost without the two runaway screens: about $0.032 against $0.037 a run.
- **Open for the rubric owner:** both arms, in every run, leave a 3-month in-progress AI role out of K2 (APP-5209, APP-5215), which the key counts. The rubric doesn't say whether a role still being built has shipped to real users; the gap never flips a decision, but it may change the key. Separately, how a part-time contract counts (the tool's K2 14 on APP-5215 in 2 runs) is still open.

## After the harness review fixes (2026-12-12)

The fixes for `docs/HUMAN_REVIEW_HARNESS.md` follow `docs/PLAN_HARNESS_FIX.md`, in two stages, each reviewed by the code review agent (`docs/reviews/`). Every review's process gaps were written back into `docs/PROCESS.md`, `docs/CODE_STANDARDS.md` and `.claude/agents/code-review-agent.md`.

- `npm run check`: pytest 136, vitest 39, Playwright 9, all green.
- Reseeded, `uv run -m agent --cap 5` on the default model: five applications in 3 min 10 s, all approved and released; the run started 5, its to-do list held 5, nothing was left to screen, and 20 stayed waiting. `uv run scripts/evaluate.py`: 4 of 5 right on every check, as before the fixes (APP-5005 misses its score band again).
- With the goal-style `screen.md`, the screener read all 12 sections in its one batched call, not the six it suggests, so each later model call carries about 1,200 more input tokens.

## Harness live results (2026-12-05)

- `uv run -m agent --cap 5` on the default model, reseeded: five applications worked on their own in 2 min 23 s, the to-do list filled in and was ticked off on the dashboard, and the other 20 stayed waiting. All five approved and released.
- `uv run scripts/evaluate.py` on those five: 4 of 5 right on every check (APP-5005 missed its score band); the other 20 count as no screen. The first try, before the queue agent was told its cap, put all 25 on its to-do list and got 2 of 5 right.
- One application on each server, each with the screen forced and valid:
  - OpenRouter, default model: APP-5001, approve, 100.0, released, 27 s.
  - Ollama `qwen3.5:9b-32k`: APP-5002, approve, 87.0, 1 min 42 s.
  - vLLM `Qwen3.6-35B-A3B` 4-bit on one Runpod RTX PRO 4500: APP-5003, approve, 78.6, released, 55 s. The pod was deleted straight after; it cost $0.14.

## Pilot results on the dev queue (`openai/gpt-6-luna`, the pilot's default, 2026-11-29)

All 25 applications screened: 9 approved and released, 2 rejected on K4 and released, 9 rejections waiting for sign-off, 5 holds.

- `uv run scripts/evaluate.py --tiny`: decision 5/5, knock-outs 5/5, C1 and C3 1/1, score band 1/1, overall 5/5.
- `uv run scripts/evaluate.py`: decision 24/25, knock-outs 22/25, C1 and C3 11/11, score band 10/10, overall 22/25. Misses: APP-5021, APP-5022 (knock-outs), APP-5023 (decision and knock-outs).

## Model comparison (Week 1 Day 4 challenge, 2026-12-02)

`labs/week1day4challenges.ipynb` charts the pilot agent, unchanged, on six setups. The results are in `labs/results/`, one JSON file per setup. On Ollama the models need a 32k context, which the `qwen3.5:4b-32k` and `gemma4:e4b-32k` aliases give them; Ollama's default of 4096 tokens cuts off the rubric. The Runpod pods ran `vllm/vllm-openai:v0.34.0` on one RTX PRO 4500 Blackwell (32 GB, $0.72 an hour) and were deleted after each run.

| Setup | Every check right | Screened | Malformed tool calls | Seconds an application | Cost for the queue |
|---|---|---|---|---|---|
| qwen3.5:4b, Ollama | 4 / 25 | 12 | 176 of 347 (51%) | 190 | $0 |
| gemma4:e4b, Ollama | 8 / 25 | 17 | 43 of 147 (29%) | 86 | $0 |
| qwen3.5:4b, vLLM | 12 / 25 | 23 | 9 of 182 (5%) | 91 | $0.56 |
| gemma4:e4b, vLLM | 10 / 25 | 19 | 55 of 191 (29%) | 33 | $0.20 |
| Qwen3.6-35B-A3B 4-bit, vLLM | 19 / 25 | 25 | 4 of 168 (2%) | 35 | $0.24 |
| Gemma-4-26B-A4B 4-bit, vLLM | 7 / 25 | 11 | 413 of 533 (77%) | 63 | $0.35 |

What it shows, for the harness build:
- The serving stack matters as much as the model: the same qwen3.5:4b malformed half its tool calls on Ollama and 5% on vLLM.
- The agent's tool design trips small models. They send `knockouts` as a JSON string or drop the `screen` wrapper on `submit_screen`, and Gemma-4-26B sends `calculate_score` its ratings in `submit_screen`'s `{rating, evidence}` shape and repeats the refused call. Flatter tools, and one ratings shape for both, should help.

## Commands

From this folder: `uv sync`, `npm install`, then:

- `npm run dev`: the backend on 8100, the dashboard on http://localhost:5273 and the agent's service on 8102
- `uv run -m agent`: one run over every waiting application, ending with a summary
- `uv run -m agent --cap 5`: a run capped at five applications; the rest stay waiting
- `uv run -m agent APP-5001`: the screener alone on one application, with no run; if it was left in progress, it carries it on
- To reseed: stop `npm run dev`, then `npm run seed` (Supabase, from `.env`) or `uv run -m backend.seed` (the SQLite file)
- `uv run scripts/evaluate.py --tiny` (or without `--tiny`): check the screens against the answer key
- `uv run -m scripts.benchmark --label "GPT-6 Luna" --where "OpenRouter"`: run the screener over the queue with one model on its own fresh database, scored against the answer key, into `labs/results/`. With `MODEL_BASE_URL`, `MODEL_NAME` and `MODEL_API_KEY` it runs on another OpenAI-compatible server, such as vLLM on a Runpod GPU; add `--hourly-cost` and `--startup-seconds` for a rented one.
- `labs/week2day1.ipynb`: the Week 2 Day 1 lab on the harder applications (`data/evals/harder/`), with Langfuse tracing and two experiments: the screener counting months itself, and with the months tool, whose rules are now `backend/months.py`.
- Runs use GPT-6 Luna on OpenRouter only. Ollama is no longer used (2026-12-12: it throttled the laptop; its models were deleted). A cross-model test runs on Runpod, when asked for.
- `npm run check`: every check

## Known limits

- There is no recruiter review yet of a hold or of an application left for a recruiter, and no re-screen.
- Applications are screened one at a time.
- One agent at a time: a run still alive in another terminal looks stopped, so a new run takes over its applications, and `uv run -m agent <id>` takes over a live screen of that application. The backend's idempotent screen, count and release keep anything from happening twice, but model calls are wasted. A stopped screen alone is carried on by `uv run -m agent <id>`, not by a run.
- The queue page doesn't notice a new run once it is showing a finished one, until it is reloaded.
- The model timeout is 120 seconds per read, so a stream that trickles in slower than that never times out; kill the agent, and the next run (or `uv run -m agent <id>`) carries the application on.
- When the screener ends without a screen, its closing reply can contain markdown, shown as plain text in its steps.
- If settling an attempt fails twice (the backend down), an application with no screen stays in progress until its run finishes, and the run can start no other application meanwhile; one alone stays in progress until `uv run -m agent <id>` carries it on. A screened one never blocks its run.
- If the `sign_off` node's read fails, the thread stops before it pauses, so the service leaves it, and the sign-off that follows waits for the next run.
- Without `DATABASE_URL` the checkpoints are in memory, one process each: the service can't see a thread the CLI paused, so a sign-off waits for the next run.
- A carry-on after a kill gets a fresh step limit of 60.
- Ctrl-C in a queue run leaves the run unfinished but lets the current screen finish (the screener runs on the queue agent's tool thread); a kill stops it partway.
- A release a later run makes directly, outside the graph (a screened application whose thread wasn't paused), isn't traced in Langfuse; the backend still records its `release` step.
- The resume text isn't masked, so the dashboard and the agent see names and contact lines; the instructions tell the agent to ignore them.
- In a shell where a Node older than 22.12 comes first on PATH, vitest fails with `ERR_REQUIRE_ESM`. Use Node 26 (`.nvmrc`).

The data is ready in `data/`: 25 applications in the queue, 25 held out, 3 security cases and 2 fairness pairs. `scripts/` rebuilds and checks it, and `uv run scripts/check.py` passes on all 57. 

The pre-commit hook: git has one hook for the whole repo, and it reads UnderCover's `lefthook.yml`. To add this folder's jobs, the repo root has a `lefthook-local.yml`, which git ignores through `.git/info/exclude`, containing:

```yaml
extends:
  - community_contributions/shashank-jams/lefthook.yml
```

Update this file as you build.
