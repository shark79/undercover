# Process

Run everything from this folder, `community_contributions/shashank-jams/`. `uv sync` and `npm install` here install everything. `npm run dev` starts the backend, the dashboard and the agent's service. `npm run seed` resets the queue on Supabase; stop `npm run dev` first.

`npm run check` runs every check:

- Python: ruff (lint and format), pyright, and pytest with 80% coverage
- TypeScript: ESLint, Prettier, tsc, and vitest with 80% coverage
- Playwright end-to-end tests

The pre-commit hook runs the format, lint, type and unit test checks on every commit that touches this folder.

## Planning

When asked to plan, as in "Please plan the screening pilot", write the plan to `docs/PLAN.md` and write no code.

- Split the work into phases, usually 5 or 6, each building on the last.
- Give each phase detailed success criteria that you can verify yourself: tests that pass, commands and their output, API calls and their responses, and pages you check in the browser with the Playwright MCP server. Write each one as a checkbox.
- Say where each business rule is enforced (the backend, per `docs/CODE_STANDARDS.md`), and for each failure the spec says must not spread, which calls are on its path and what happens when each one fails. Give each of those a success criterion with a stub-model test that makes that call fail at the harmful moment: after the step it must not undo, inside a run with another item after it.
- When a plan adds or widens a status, adds a guard, or removes a cleanup, list every reader and writer of that status or those rows (guards, counts, queries, endpoints) and say what each now does; for a removed cleanup, name what now clears each state it used to clear.
- Where a rule turns missing data into unclear, state the bounds the known data still give, and add a success criterion where the missing data can't change the result.
- When a plan adds a per-run limit or slot, say what frees each slot on every exit path (success, an error, retries running out, a kill), and add a success criterion at the smallest limit (N=1) with the failing item first.
- When a plan lets an error through for a retry, list every function on the retry's path that catches exceptions (the first try's and each later one's), and say what each does with that error.
- For every wait on a shared resource (a connection pool, a lock, an HTTP client), give its timeout and what happens when it expires, at the largest concurrency the plan allows.
- For every lock, name the rows it covers and how many writes queue on it at the largest concurrency. One lock that every write takes is a bottleneck however short it is held: across a network each write holds it for its round trips. For each write the plan says needs no lock, quote its statements and show it does no check before the write.
- Check every success criterion against `docs/CODE_STANDARDS.md`. A criterion that needs a rule broken (such as the dashboard checking a limit before sending) is rewritten so the backend's refusal, shown by the dashboard, meets it.
- When rows gain a kind that some operations must never touch (a copy, an archived row), each write operation on those rows refuses that kind itself; a filtered read list is not the guard.
- For each process-wide resource built lazily (a pool, a client, a cached singleton), list every entry point that can reach it first (the service, a CLI, a notebook, a dispatch's branches), and build it in each one before any fan-out.
- Check each library claim that depends on configuration (a log level, a default timeout, an inherited context) against the installed code, not the docs, and say in the plan that you did.
- Then stop and wait until you are asked to implement the plan.

## Implementing

When asked to implement the plan, as in "Please implement the plan for the screening pilot", build every phase in order without stopping. For each phase:

1. Build it, with tests.
2. Check every success criterion and fix whatever fails.
3. Review it: run the code review agent, as below, and fix what it finds.
4. Tick off its criteria in `docs/PLAN.md`, and rewrite every plan line the build departed from (design, rule table, failure paths, criteria), saying why. Update `docs/STATUS.md`. When a phase adds or changes a table's columns, say in `docs/STATUS.md` how to reset each store that already exists, SQLite and Supabase, with its command.
5. Commit. The pre-commit hook runs the checks; if it fails, fix the problem and commit again.

When the last phase is done, run `npm run check` and report the results.

## Reviewing

Green checks are not a review. The code review agent (`.claude/agents/code-review-agent.md`) reviews every stage of a build: after each phase, after each round of review fixes, and before handing work over. It only reads: it never writes or changes a file. The agent type is registered only when the coding agent starts in this folder; otherwise dispatch an agent type whose tools are read-only (Read, Grep, Glob and Skill, such as `security-auditor`), told to read and follow `.claude/agents/code-review-agent.md`. Write the stage's diff to a file in your scratchpad, and give the agent the stage, the plan or brief it follows and that file's path. It loads `superpowers:requesting-code-review`, reads the changes against `docs/SPEC.md`, `docs/CODE_STANDARDS.md` and the plan, and answers each question with the place in the code:

- Where is each business rule enforced? Anything deterministic checked only in an agent's tool, a prompt or the dashboard moves to the backend.
- For each failure the spec says must not spread, what happens when each call on its path fails, including the cleanup and reporting after the error? Is there a test that makes each one fail?
- Is any logic, wording, limit or backend path written twice? Is error text matched as a string anywhere?
- Do the agent's tools sit in one module, apart from the harness?
- Are the agent's instructions a goal, inputs and a definition of done, with no backend rule restated?
- Does anything act on more than it owns, such as recovery that touches work another process started?

Save its summary, word for word, to `docs/reviews/<stage>.md`, such as `docs/reviews/HARNESS_FIX_1.md`. The plan the agent reviews against lives in `docs/` (for fixes after a review, `docs/PLAN_<NAME>_FIX.md`), never only in a scratchpad, which a restart can clear. Fix every Critical and Important finding before ticking the phase or handing over, then run the agent again on the fixes. A design the plan prescribed is reviewed too: if the plan was wrong, say so and fix the plan.

### Improving with every review

Every review, the agent's or a person's (such as `docs/HUMAN_REVIEW_HARNESS.md`), also improves the process, so the same class of mistake is caught earlier next time:

1. For each Critical or Important finding, ask which rule or review question should have caught it. The agent reports this under "Process gaps".
2. If none did, add one: a rule in `docs/CODE_STANDARDS.md`, a question above, a "Check" line in `.claude/agents/code-review-agent.md`, or a step in this file. Write it for the class of mistake, keep it to a line, and merge it with an existing rule rather than piling up near-duplicates.
3. Commit those changes with the fixes, and say in the hand-over what was added and why.
4. When a phase or a fix changes how a rule or a recovery behaves, update every line in `docs/` and every docstring that states it, in the same change: search for the old wording. When a phase removes a cleanup that a later phase replaces, say in Known limits what stays stuck meanwhile and how to clear it.

## Rules

- Add tests with each change. Tests never call a model; use a stub model.
- Outside a plan, commit each change once you have checked it.
- Run `npm run check` before you hand work over.
- Never use `git commit --no-verify`.
- Before a paid eval run, do one small run of the whole path (every experiment and every run, back to back, on the tiny set) and confirm no item failed or ended without a result.
- Before writing up an eval, list the items behind each reported difference from a per-item misses table, and name them in the write-up. Run each arm enough times that one run's luck can't make the difference (two runs showed a decision gain that five did not).
- Never lower a threshold, turn off a rule or exclude a file to get a green run. If a rule looks wrong, stop and ask.
- Keep `docs/STATUS.md` up to date.
- Never push.
- Don't open `data/evals/` unless you're asked to.
- Change nothing outside this folder.
- Everything must work on Windows: write `package.json` scripts as `uv run` commands or `.mjs` files.
