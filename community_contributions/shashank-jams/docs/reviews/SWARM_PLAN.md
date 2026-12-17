# Review: the swarm plan

An independent review of `docs/PLAN_SWARM.md`, as the student pasted it, word for word.

Important findings
A rate-limited application left in progress blocks its own dispatch. The backend's limit counts unscreened in-progress applications in the run, and the leftover keeps one of the N slots for the rest of the dispatch. At N=1 nothing else gets screened, and in the N=1 comparison arm the other 24 copies would be scored as holds. Fix: free the slot when the retries run out, and test at N=1 with the rate-limited application first.
A retry can be refused by its own count. An application retrying after a rate limit is already in progress in the run, so the N check counts it. Fix: leave the application itself out of the count. Only run the "second try" when its attempts went up, not after a refused start.
The carry-on path catches the rate limit the retries need to see. The plan lets rate-limit and timeout errors through try_screen only. But a retry goes through try_carry_on, whose except Exception (agent/screener.py) catches it and fails the attempt. Fix: let both error types through try_carry_on too, and test both paths.
A run can stay running and block every later start.
The service calls stop_running_runs at startup, but npm run dev starts the service and the backend together, so the backend may not be up yet.
A finish_run that fails at the end of a dispatch leaves the run running.
Fix: call stop_running_runs every time the service accepts a start, and clear its busy flag in a finally.
The backend's waits aren't designed. The plan covers the checkpointer pool only. At N=25, writes queue on the backend's 4 connections and the one database-wide lock. SQLAlchemy's pool, psycopg's pool and the agent's HTTP client each give up after 30 s, so screens could fail "for want of a connection", which the brief forbids. The plan also has nothing that measures the lock's cost at N=25, which the brief asks for.
Evaluation copies show on the queue page. get_latest_run returns the newest run of any kind, so after an evaluation the run panel lists its copies.
Minor findings worth knowing
The retry counter would always read 0, because openai's "Retrying request" log line is off unless the logger is set to INFO.
Picking the tiny set means reading the answer key, which the plan's own rule table forbids. Seed tiny onto labelled_applications instead.
The plan reverses Decision 1 from PLAN_DURABLE: a dispatch would now carry on applications screened alone in another terminal. That should be a decision for you, not just a line in Known limits.
The comparison doesn't count failed or left-in-progress applications per arm. It also misses forced screens quietly becoming "checked" under rate limits. Both could make the N=25 arm look worse on quality when it isn't.
Library claims checked against the installed code
Confirmed:
RetryPolicy with error_handler.
ChatOpenAI raising ModelRateLimitError and ModelTimeoutError.
A fresh contextvars.Context() keeping the screener apart from the dispatcher.
One PostgresSaver per thread on a shared pool.
max_concurrency capping the branches.
OpenRouter's usage.cost reaching the reply's metadata.
Doesn't hold: the retry counter's log line, as above.
I read the code behind findings 1 and 3 myself, and both are real.

Verdict: Phase 1 can start now, with three of the minor fixes folded in (retry-count logging, failed-attempt cost, the run_id input). Phase 2 needs plan edits for findings 1, 2, 3 and 5, Phase 3 for finding 4, and Phase 4 for finding 6 and tiny. The review also proposes 5 new lines for PROCESS.md and the reviewer file, one per gap that should have caught these.

## What was done

Each finding was checked against the code before the plan changed: `in_progress_in` and `start_run_screening` (findings 1 and 2), `try_carry_on`'s `except Exception` at `agent/screener.py:160` (3), the 30-second defaults of SQLAlchemy's `QueuePool`, psycopg's `ConnectionPool` and `agent/api.py`'s client (5), `get_latest_run` (6), and the `openai._base_client` logger's effective level, WARNING (the retry counter). All hold.

- **Finding 1:** a new `parked` flag. When the retries run out, the `error_handler` calls `park_screening`, which keeps the application in progress with its attempt but out of the run's count; starting or carrying it on clears the flag. Test at N=1 with the rate-limited application first.
- **Finding 2:** the N check leaves out the application it is for. The second try runs only when the application's attempts went up.
- **Finding 3:** `try_carry_on` lets `ModelRateLimitError` and `ModelTimeoutError` through too, as `try_screen` does; both paths tested.
- **Finding 4:** the service calls `stop_running_runs` on every accepted start, not at startup, and clears its busy flag in a `finally`.
- **Finding 5:** the waits are designed: each pool and the agent's HTTP client wait up to 300 seconds rather than 30, and the backend measures its write-lock waits (count, total, longest), which the live run at N=25 reports.
- **Finding 6:** the queue page reads `get_latest_dispatch`, which returns only dispatches.
- **Minor:** the retry counter sets its logger to INFO; tiny is seeded onto `labelled_applications`; the reversal of `docs/PLAN_DURABLE.md`'s Decision 1 is a decision in the plan (recommended: a dispatch carries on only applications in progress in a run, and leaves a screen started alone to its own command); the scoreboard counts each evaluation's failed attempts, applications left in progress, and forced and checked screens. Phase 1 also records a model call's cost when the node fails after it, and `record_model_call`'s `run_id` is a required, nullable input.
- **Process:** six lines added, one per gap (the review proposed five; the library-claim line is the sixth): three in `docs/PROCESS.md`'s Planning section (what frees each slot; every catch on a retry's path; every wait's timeout at the largest N), two Check lines in `.claude/agents/code-review-agent.md` (an item counting against itself; a "latest" read returning rows of the wrong kind), and one line under Planning that a library claim depending on configuration is checked against the installed code.
