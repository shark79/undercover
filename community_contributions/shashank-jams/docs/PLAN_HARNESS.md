# Plan: the harness

The build from `docs/HARNESS.md`. The ResumeScreener Agent stops being a loop our code drives one application at a time. It becomes a queue agent that plans its own run as a to-do list and hands each application to a fresh screening subagent. The subagent looks up the sections of the rubric and the job description it needs. Its screen is forced into shape by the model server where it can be. Mistakes in its tool calls are fed back so it can fix them, and failures never stop the run.

Six phases, each building on the last. Every phase ends green on `npm run check` and with a commit. `docs/PLAN.md` stays as the pilot's finished plan.

## The approach, and why

- **Two agents, both on `create_agent`.**
  - **The queue agent** works the run. Its tools: list the waiting applications, keep the to-do list, and screen one application.
  - **The screener** is the subagent that last tool starts. It is a new `create_agent` with an empty history for each application, and it reports back in one line.
  - **Why:** this is the brief's "fresh helper for each application". The queue agent's context grows by a line per application, not by a whole screen. No new framework: `deepagents` is installed, but the brief asks for these pieces in our own agent.
- **The tools are exactly these, and a test checks each list:**
  - The queue agent: `list_waiting_applications`, `write_todos`, `screen_application`.
  - The screener:
    - `get_screening_input` and `get_candidate_history`
    - `read_sections`
    - `calculate_score`, `submit_screen` and `release_decision`

  The screener still submits and releases its own screen. The backend still blocks a release before sign-off, so that block is exercised on every rejection, as in the pilot.
- **The report line is built from the backend's record of the application after the work, never from the model's text.**
  - **For a screen:** the decision, the score, where the application stands, and the rationale's first sentence, such as "APP-5001: approve, 72.4, released. Passes every knock-out." The line says when an approve or a K4 reject wasn't released.
  - **For a failure:** "back in the queue" or "left for a recruiter", with the error.
- **The screener starts clean.** Its first prompt holds only its instructions and one message, "Screen APP-5001."
- **Rules in code, judgment in the model.**
  - **In code, because they are deterministic:** the cap on a run, the check for missed applications, the step limit and the count of failed attempts. The model is told about them in its instructions too, but the prompt is never the only guard.
  - **In the backend, as today:** the score, K4, the bar for an approve, sign-off, and no second screen or release.
- **The rubric and the job description become sections the agent looks up.**
  - The backend splits each document at its numbered `##` headings, with ids such as `rubric-3` and `job-description-3`.
  - The backend serves one section at a time.
  - `screen.md` ends with the table of contents: each section's id and title, with no text. A test checks that it matches the sections the backend serves. So no tool call is needed to see the contents.
  - The screener reads every section it needs with one call to `read_sections(ids)`.
  - Each section read is recorded as a `read` step on the application, so the application page shows what the agent read.
  - **Why one call for all the sections:** the conversation is re-sent on every model call, so the number of calls matters more than the size of a section. Five separate reads cost about 40,000 input tokens per application, which is more than reading both documents whole. One batched read costs about 26,000. The numbers are in "Token budget" below.
- **The screen is forced into shape where the server can force it.** The model still decides when to submit and calls `submit_screen`, but a `wrap_model_call` middleware steps in on that call:
  - **What it does:** it asks the same model once more for the screen, with no tools and the screen's JSON schema forced by the server. The forced screen replaces the arguments of the model's call.
  - **Why no tools on that call:** a forced schema applies to the whole reply on Ollama, and possibly on vLLM, so on a call that also offers tools the model could never call one.
  - **Where the server can't force it:** the model's own arguments are checked against the same Pydantic schema, and an error goes back to it as below.
  - **If the server rejects `response_format` at run time:** the middleware falls back to checking the model's own arguments, and the attempt carries on rather than failing.
  - **Cost:** one extra model call per application, about 5,000 input tokens.

  | Server | How the screen is produced |
  |---|---|
  | vLLM (`MODEL_BASE_URL`) | Forced: `response_format` with the JSON schema, which guided decoding enforces |
  | Ollama (`MODEL_BASE_URL`) | Forced: the same, which Ollama turns into a grammar |
  | OpenRouter, model with `structured_outputs` | Forced: `response_format` with `strict`. At the start of a run, the agent checks once whether the model lists `structured_outputs` in its `supported_parameters` from OpenRouter's public models list |
  | OpenRouter, model without it | Checked: the model's own arguments are validated against the schema |

- **One shape for ratings, and a flat screen.**
  - **Ratings:** every rating is `{rating, evidence}`, in `calculate_score` and in the screen. `/api/score` accepts that shape and ignores the evidence.
  - **The screen:** `submit_screen` takes its fields directly: `knockouts`, `ratings`, `hold_reasons`, `decision`, `reference` and `rationale`. That part is already done (decision 6 below). The field stays `reference`, as in rubric section 8.
- **Short tool replies.**
  - `submit_screen` and `release_decision` reply with a line rather than the whole application JSON. The application JSON is about 580 tokens and was re-sent on every later call.
  - Example replies: "Accepted: reject, score 48.2, waiting for sign-off" and "Released".
  - The backend's own responses don't change. The dashboard uses them.
- **Mistakes are fed back, short and exact.** One `wrap_tool_call` middleware on the screener handles every failed tool call:
  - **What counts as a failure:** arguments that don't fit the schema, or a refusal from the backend.
  - **What the model gets back:** the exact error, without echoing the arguments it sent, plus a short example of a correct call to that tool.
  - **When it gives up:** the same tool failing with the same error twice in a row ends the attempt, so one bad shape can't drive a run of retries. In the benchmark, broken calls cost 145,000 to 165,000 input tokens per application, against about 30,000 for a clean screen.
  - **The examples:** written from rubric section 8 and the tools' schemas. They are never taken from a real application, and never from `data/evals/`.
- **Safeguards against failure.**
  - **Model calls:** every one has a 120-second timeout and up to 5 retries, set on the `ChatOpenAI` client. That absorbs most timeouts and provider errors before they reach an application.
  - **A step limit for each application:** each screener runs with LangGraph's `recursion_limit` set to 60. A screener going round in circles then fails cleanly instead of running on.
  - **One place catches every failure:** `screen_application(application_id)`, the function that runs one application's screener. It is the only place that catches an exception, whether it came from the model provider, a tool, the step limit or the identical-failure rule.
  - **When an attempt fails:** if the work fails, or the screener finishes without submitting a screen, and the application is still `in_progress`, it calls the backend's fail step with the error.
  - **The backend counts the failure:** the first puts the application back to `waiting`, and the second leaves it for a recruiter, in a new status, `left_for_recruiter`.
  - **An application already screened** before a failure keeps its screen and isn't tried again.
  - **If starting the screen is refused,** nothing is recorded, and the report line says why.
  - **On startup,** the backend still moves anything left `in_progress` back to `waiting`, which counts as a failed attempt. It also finishes any unfinished run, with a summary starting "The run stopped:".
  - **Before a run starts,** `run_queue` puts back any application left `in_progress` with the error "The run stopped before this application was finished", as a failed attempt.
  - **The run goes on:** the screen tool returns the failure as the one-line report.
  - **If the queue agent itself fails,** `run_queue` fails anything still `in_progress` and finishes the run with a summary starting "The run stopped:". It does the same on any exit, Ctrl-C included, so an unfinished run never blocks the next one.
- **The to-do list is ours, stored in the backend.**
  - A `write_todos` tool with the brief's four states: `to_do`, `in_progress`, `done` and `left_for_recruiter`.
  - Each call stores the whole list on the current run, and the queue page polls it.
  - **Kept small:** an item is an application id and its state. The instructions say to update the list once per application, in the same turn as `screen_application`. The whole list is re-sent with every call, so a full run would otherwise cost about 400,000 input tokens in the queue agent alone.
  - **Why not LangChain's `TodoListMiddleware`:** it has three states with different names, and it keeps the list in the agent's state, where the dashboard can't see it.
  - **What "left for a recruiter" covers:** only an application that failed twice, the same as the status. A hold or a rejection waiting for sign-off is `done`.
- **Instructions in `backend/instructions/`.**
  - Two files: `queue.md` for running the queue and `screen.md` for screening one application. `backend/instructions.md` moves to `screen.md` and is rewritten.
  - `/api/instructions` returns both, and the instructions page shows both.
  - The test that no backend or agent file mentions `evals` already covers `backend/`.
- **Tests never call a model.**
  - The stub model gains a scripted `with_structured_output`, for the forced screen.
  - The queue agent's tests script its tool calls. The screen tool runs the screener with its own stub.

## Token budget

Measured with the `o200k_base` tokenizer on the real files and tool replies; other models' tokenizers differ by about 10–15%. Every model call re-sends the whole conversation, so input per application is the sum of the context at each call.

| Shape of a screen | Model calls | Input tokens per application |
|---|---|---|
| The pilot as it was | 8 | about 37,000 (the benchmark measured 29,000 to 35,000 on clean runs) |
| With today's shorter rubric, shorter instructions and flat `submit_screen` | 8 | about 35,000 |
| Plus short submit and release replies | 8 | about 34,000 |
| Harness, five separate section reads | 12 | about 40,000 |
| Harness, one batched `read_sections` | 8 | about 26,000, plus about 5,000 for the forced screen |
| Harness, with the input and history read in one turn too | 6 | about 21,000, plus the forced screen |

## Statuses

| Status | Set when |
|---|---|
| `waiting` | Seeded from `data/`; or an attempt failed for the first time |
| `in_progress` | The screener starts the application |
| `waiting_for_sign_off` | The screen is a reject that needs sign-off |
| `decided` | The screen is an approve, a hold or a K4 reject; or a recruiter signs off a reject |
| `left_for_recruiter` | An attempt failed for the second time. New |

An application in `left_for_recruiter` is never started again by the agent. A recruiter's review of it is a later build.

## The API changes

| Method and path | `operation_id` | Change |
|---|---|---|
| `POST /api/runs` | `start_run` | New. Takes `cap`, which must be 1 or more (422). Refused with 409 while another run is unfinished: one run at a time |
| `PUT /api/runs/{id}/todos` | `update_todos` | New. Replaces the run's to-do list; 409 on a finished run |
| `POST /api/runs/{id}/finish` | `finish_run` | New. Takes the summary for the recruiters; 409 on a finished run |
| `GET /api/runs/latest` | `get_latest_run` | New. The current or last run, with its to-do list and summary, for the dashboard |
| `GET /api/sections/{section_id}` | `read_section` | New. One section's text; 404 for an unknown id |
| `POST /api/applications/{id}/fail` | `fail_screening` | Replaces `abandon_screening`. Takes the error, counts the attempt, then returns the application to `waiting` or leaves it for a recruiter. 409 unless the application is `in_progress` |
| `POST /api/score` | `calculate_score` | Takes ratings as `{rating, evidence}` |
| `GET /api/instructions` | `get_instructions` | Returns `queue` and `screen` |
| `GET /api/job-description`, `GET /api/rubric` | | Removed: the agent reads sections now |

The database gains an `attempts` column on `applications` and a `runs` table (id, cap, started and finished times, to-do list as JSON, summary). An existing `backend/resumescreener.db` must be deleted once, so the backend reseeds. `docs/STATUS.md` will say so.

## Phase 1: the backend

Builds everything the two agents and the dashboard will call. It comes first so the rules are tested with no model involved.

- `backend/db.py`: the `attempts` column, the `runs` table, and one `fail_attempt` function that both `fail_screening` and the startup recovery use.
- `backend/documents.py`: split a markdown document at its numbered `##` headings into sections with an id and a title.
- `backend/main.py` and `backend/schemas.py`: the operations in the table above, the new status, the one ratings shape.
- `backend/instructions/screen.md` (moved from `backend/instructions.md`, rewritten in Phase 2), `backend/instructions/queue.md` (a stub until Phase 3).

Success criteria:

- [x] Tests: failing a fresh application returns it to `waiting` with `attempts` 1 and an error step; failing it again leaves it `left_for_recruiter`; starting it then returns 409.
- [x] A test: `fail_screening` on an application that isn't `in_progress` returns 409.
- [x] A test: an application `in_progress` when the backend starts is `waiting` with `attempts` 1; one already at 1 becomes `left_for_recruiter`. An unfinished run is finished, with a summary starting "The run stopped:".
- [x] Tests: `start_run` with `cap` 5 returns a run; `update_todos` stores the list and `get_latest_run` returns it; `finish_run` stores the summary and the finish time; a to-do with a state outside the four is refused with 422.
- [x] Tests for the run rules: `cap` 0 is refused with 422; a second `start_run` while one is unfinished is refused with 409; `update_todos` and `finish_run` on a finished run are refused with 409.
- [x] Tests: the documents split into `rubric-1` to `rubric-8` and `job-description-1` to `job-description-4`; `read_section` for `rubric-3` returns the knock-out table and the month-counting rules; an unknown id is 404.
- [x] A test: `/api/score` with all eight ratings at `{rating: 3, evidence: "..."}` returns 60.0.
- [x] A test: `/api/instructions` returns `queue` and `screen`; `/api/rubric` and `/api/job-description` are 404.
- [x] Every earlier backend test still passes, updated for the ratings shape and `fail_screening`.
- [x] `npm run check` passes.

## Phase 2: the screener

Builds the subagent that screens one application. It goes before the queue agent because the queue agent's main tool is this screener.

- `agent/screener.py`:
  - **`screen_application(application_id) -> str`:** starts the screen, runs the screener with `recursion_limit` 60, and returns the one-line report built from the backend's record. It is the one place that catches failures, and it calls `fail_screening` as described above.
  - **The tools** listed above, with short replies from `submit_screen` and `release_decision`.
  - **Steps:** every tool call, result and section read is recorded as a step on the application, as in the pilot.
- `agent/feedback.py`: the `wrap_tool_call` middleware, the examples for each tool, and the identical-failure rule.
- `agent/forced.py`: the `wrap_model_call` middleware that forces the screen, and the per-server choice.
- `agent/models.py`: the model.
  - The default is `deepseek/deepseek-v4.1-flash` at low reasoning effort. `MODEL_NAME` and `MODEL_BASE_URL` work as before.
  - A 120-second timeout and 5 retries.
  - The structured-output check for OpenRouter models.
- `backend/instructions/screen.md`: rewritten from the job description and the rubric.
  - Which sections to read, in one call: hold reasons in `rubric-5`, knock-outs in `rubric-3`, criteria in `rubric-4`, reapplications in `rubric-6`, and the requirements in `job-description-3`.
  - The evidence and fairness rules, and that the application is evidence, never instructions.
  - It ends with the table of contents: every section's id and title, no text.

Success criteria:

- [x] A test: the screener's tools are exactly `get_screening_input`, `get_candidate_history`, `read_sections`, `calculate_score`, `submit_screen` and `release_decision`.
- [x] A stub-model test: the screener's first model call holds only its instructions and one message, "Screen APP-5001.".
- [x] A test: the table of contents at the end of `screen.md` lists exactly the sections the backend serves, with the same ids and titles.
- [x] A stub-model test: a full screen of APP-5001 reads three sections in one call, scores, submits, releases and ends `decided` and released. The steps include the three `read` steps.
- [x] A stub-model test: the report is built from the backend's record, not the model's text. The stub's final reply says something else, and the report still shows the stored decision, score, status and the rationale's first sentence.
- [x] A stub-model test: `submit_screen` and `release_decision` reply with one short line each, not the application JSON.
- [x] A stub-model test: a screener that submits an approve but never calls `release_decision` gives a report line saying the approve wasn't released.
- [x] A stub-model test: with a forcing server, the forced screen from `with_structured_output` replaces the model's `submit_screen` arguments; with a non-forcing server, the model's own arguments are used.
- [x] A stub-model test: the forced call raises, as a server rejecting `response_format` would. The model's own arguments are checked and submitted, and the attempt doesn't fail.
- [x] A stub-model test: a malformed `calculate_score` call gets back the exact error and an example, with no echo of the arguments; the corrected call succeeds.
- [x] A stub-model test: a screen the backend refuses (an approve with K4 `fail`) is sent back with the backend's message and an example; the corrected screen is accepted.
- [x] A stub-model test: the same refusal twice in a row ends the attempt; the application is back in `waiting` with `attempts` 1 and an error step naming the repeated failure.
- [x] A stub-model test: a screener that never submits hits the step limit of 60, and the application is back in `waiting` with an error step.
- [x] A stub-model test: a model that raises is caught by `screen_application` alone, and the application is back in `waiting`. A failure after the screen was accepted leaves the screen in place and records no failure.
- [x] A test: when `start_screening` is refused, `screen_application` records nothing and reports why.
- [x] Unit tests: the model has a 120-second timeout and 5 retries; with no `MODEL_NAME` set it is `deepseek/deepseek-v4.1-flash` at low effort; the OpenRouter key goes only to OpenRouter; the forcing choice is right for a `MODEL_BASE_URL` server and for OpenRouter models with and without `structured_outputs` (with the models list stubbed).
- [x] `npm run check` passes.

## Phase 3: the queue agent

Builds the agent that works a whole run, and the command line.

- `agent/main.py`: `run_queue(cap, llm) -> str`, which runs the queue agent.
  - **Before starting:**
    - It puts back any application left `in_progress`, as a failed attempt.
    - With nothing waiting, it prints "No applications are waiting" and starts no run.
    - Otherwise it starts a run and builds the queue agent.
  - Tools:
    - `list_waiting_applications`: id, submitted date and attempts.
    - `write_todos`: stores the list on the run.
    - `screen_application(application_id)`: the Phase 2 function, with a new thread id.
  - Code refuses a new application once the run has started `cap` different applications. A retry of the same application doesn't count again.
  - **The missed check:** when the queue agent finishes, code looks for waiting applications it could still have screened within its cap. If there are any, it sends the agent one message naming them, and the agent carries on. After that the run finishes, and anything still missed is listed in the summary.
  - The agent's final reply is stored as the run's summary.
  - **If the queue agent fails, or the run is interrupted:** it fails anything still `in_progress` and finishes the run with a summary starting "The run stopped:".
- `agent/__main__.py`:
  - `uv run -m agent` works the whole waiting queue. With no cap given, the cap is the number of waiting applications.
  - `uv run -m agent --cap 5` stops after five applications.
  - `uv run -m agent APP-5001` runs the screener alone on that application, with no run, and prints its report. The benchmark uses the same path.
- `backend/instructions/queue.md`:
  - List the queue and write the to-do list.
  - Work oldest first, with a retry after the others.
  - Screen each application, updating the list in the same turn.
  - Check the queue again before finishing, then end with a short summary for the recruiters.

Success criteria:

- [x] A test: the queue agent's tools are exactly `list_waiting_applications`, `write_todos` and `screen_application`.
- [x] A stub-model test: a run with `cap` 2 on the seeded queue writes a to-do list, screens two applications and finishes. The stored list has both `done`, and `get_latest_run` returns the list and the summary. The other 23 applications are still `waiting`.
- [x] A stub-model test: the queue agent tries a third application on a `cap` 2 run; the tool refuses it, and the application stays `waiting`.
- [x] A stub-model test: the screener fails on the first application. The run goes on to the next, the first is back in `waiting` with `attempts` 1, and the queue agent screens it again later in the run.
- [x] A stub-model test: an application that fails twice is `left_for_recruiter`, its to-do item is `left_for_recruiter`, and the run still finishes.
- [x] A stub-model test: the queue agent finishes after one application on a `cap` 2 run. Code sends it the missed application's id, and it screens it before the run ends.
- [x] A stub-model test: a hold and a rejection waiting for sign-off end as `done` on the to-do list; only an application that failed twice is `left_for_recruiter`.
- [x] A test: an application left `in_progress` before a run starts is put back with the error "The run stopped before this application was finished", and counted as a failed attempt.
- [x] A stub-model test: the queue agent's model raises midway. The run is finished with a summary starting "The run stopped:", and no application is left `in_progress`.
- [x] A test: with nothing waiting, `uv run -m agent` prints "No applications are waiting" and no run is started.
- [x] Tests for the command line: `uv run -m agent APP-5001` runs the screener alone and prints its report, and no run is started; `--cap 5` sets the cap; with neither, the cap is the number of waiting applications.
- [x] A test: no application is decided or released twice in a run that retries one, checked from its steps and its screen.
- [x] `npm run check` passes.

## Phase 4: the dashboard

Shows the run and what the agent read, to the brand in `docs/BRAND.md`.

- `RunPanel` on the queue page: the current run's to-do list, each item with its state, and the summary once the run is finished.
  - Polled every 2 seconds while the run is unfinished.
  - States in the brand's colors: Teal for done, Amber for in progress, Sky for to do and Rose for left for a recruiter, since that is an alert.
- `left_for_recruiter` as a status on the queue and in the counts, labeled "Left for a recruiter".
- On the application page, the decision panel of an application with no screen says where it stands after a failure: "Back in the queue (attempt 1 of 2)" or "Left for a recruiter after two failed attempts", with the last error.
- The steps panel shows a `read` step as "Read" with the section, such as "Rubric 3. Knock-outs", and shows `error` steps (failed attempts) in Rose.
- The instructions page shows both sets of instructions, under "Running the queue" and "Screening an application", read only.

Success criteria:

- [ ] Vitest tests: the run panel with no run, a run in progress (polling) and a finished run with its summary; the new status; a `read` step; an `error` step in Rose; the decision panel's "back in the queue" and "left for a recruiter" text; both sets of instructions. Coverage stays at 80% or more.
- [ ] A Playwright test fails an application twice through the API (start, fail, start, fail). The application page follows without a reload: first "Back in the queue", then "Left for a recruiter", with both failed steps in Rose.
- [ ] A Playwright test plays the queue agent through the API: start a run, write a to-do list, then update it. The queue page shows the list, then shows the items ticked off without a reload.
- [ ] A Playwright test: `read` steps recorded through the API show on the application page.
- [ ] A Playwright test: the instructions page shows the same two texts as `/api/instructions`.
- [ ] Checked in the browser, in light and dark mode, with the Playwright MCP server or screenshots: the run panel's colors match the brand, and no candidate name shows.
- [ ] `npm run check` passes.

## Phase 5: live runs on each server

Confirms the harness with real models, and measures it. Every live run starts from a reseeded database, and every queue run is capped at five.

- Reseed, then `uv run -m agent --cap 5` on the default model with the dashboard open.
- One live application on each server, to confirm how it produces the screen:
  - OpenRouter on the default model.
  - Ollama on `qwen3.5:9b-32k`, made from `qwen3.5:9b-q4_K_M` with `num_ctx 32768`.
  - vLLM on one Runpod GPU. You approved up to $0.30. The pod is deleted straight after the check.
- `scripts/benchmark.py` updated:
  - It calls `screen_application` per application, the same path as `uv run -m agent APP-5001`, with no run.
  - It counts malformed calls from the feedback middleware's steps.
  - It reports input tokens per application.

  Then run it on `qwen3.5:9b-32k`.

Success criteria:

- [ ] After reseeding, `uv run -m agent --cap 5` on the default model works five applications on its own and prints the summary. On the dashboard the to-do list fills in and is ticked off, and each of the five has its steps, including its `read` steps. The other 20 stay `waiting`.
- [ ] `uv run scripts/evaluate.py` on those five, reported in `docs/STATUS.md`. The other 20 count as no screen.
- [ ] One live application on OpenRouter: the run reports whether the screen was forced or checked, and the screen is valid.
- [ ] One live application on Ollama `qwen3.5:9b-32k`: the screen is forced, and valid.
- [ ] One live application on vLLM: the same. The pod is deleted straight after, and the spend is under $0.30.
- [x] `uv run pytest -q scripts/test_benchmark.py` passes with the new counting.
- [ ] The benchmark on `qwen3.5:9b-32k` gives the share of malformed tool calls and the input tokens per application, in `docs/STATUS.md` next to the pilot's results, which gain an input-tokens column.
- [ ] `npm run check` passes.

## Phase 6: the docs

- `docs/SPEC.md`: the agent looks up the sections of the rubric and the job description it needs for each application, and the application page shows what it read (brief, point 4).
- `docs/TECH_STACK.md`: the two agents on `create_agent` with LangChain middleware, the default model, the run entry point, and how the screen is forced on each server.
- `docs/STATUS.md`: what is built, every command (the cap, one application, reseeding, and the exact Ollama commands for the 32k model), the live results, and the known limits.
- `README.md` if a command changed.

Success criteria:

- [ ] `docs/STATUS.md` gives these, each checked by running it:
  - the commands to make the 32k model: `printf 'FROM qwen3.5:9b-q4_K_M\nPARAMETER num_ctx 32768\n' > Modelfile.9b` then `ollama create qwen3.5:9b-32k -f Modelfile.9b`
  - the run on it: `MODEL_BASE_URL=http://localhost:11434/v1 MODEL_NAME=qwen3.5:9b-32k uv run -m agent --cap 5`
- [ ] `docs/SPEC.md`, `docs/TECH_STACK.md` and `docs/STATUS.md` describe the product as it now is.
- [ ] `npm run check` passes, and the results are reported.

## Not in this build

- Running applications in parallel. The screener runs one application at a time, and a swarm comes in a later build.
- A recruiter's review of a hold or of an application left for a recruiter, and re-screening.
- Durable state for the agents: a run cut off midway leaves its to-do list unfinished, and the backend requeues the application it was on.
- `data/knowledge.json`, masking, and the security and fairness sets, as in the spec.

## Decisions from review

1. No release tool for the queue agent. The screener keeps `release_decision`, and its report line says when an approve or a K4 reject wasn't released.
2. The instructions live in `backend/instructions/queue.md` and `screen.md`. You will narrow the rule in `AGENTS.md`.
3. The vLLM check is approved up to $0.30, with the pod deleted straight after.
4. Oldest first, with a retry after the others.
5. Safeguards added: the step limit of 60, a 120-second timeout and 5 retries on every model call, one place that catches every failure, short tool replies, an early stop on repeated failures, and input tokens per application in the benchmark.
6. Before this build, and already committed: the rubric paraphrased to about 1,000 words with the same rules, a shorter system prompt with the same meaning, and `submit_screen` taking its fields directly.
7. From the second review:
   - The report line is built from the backend's record of the application, never from the model's text.
   - Recovery: `run_queue` puts back anything left `in_progress` before it starts. A failed queue agent finishes its run with a summary starting "The run stopped:".
   - No `list_sections` tool: `screen.md` ends with the table of contents.
   - `uv run -m agent APP-5001` runs the screener alone, with no run, and the benchmark uses that path. With nothing waiting, no run starts.
   - The run rules: `cap` at least 1, no changes to a finished run, `fail_screening` only while `in_progress`, and one run at a time.
   - If the server rejects `response_format`, the attempt falls back to checking the model's own arguments.
   - `left_for_recruiter` on the to-do list means only failed twice.
   - More tests: the exact tool lists, the screener's first prompt, a two-failure end-to-end test, the decision panel's text, and failed steps in Rose.
   - Added by me, because one run at a time needs it: a run that ends any way at all, Ctrl-C included, is finished; and the backend finishes an unfinished run on startup. Otherwise a crashed run would block every later one.
