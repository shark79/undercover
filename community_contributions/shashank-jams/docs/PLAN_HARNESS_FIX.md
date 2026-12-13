# Plan: fixing the harness after review

The fixes for `docs/HUMAN_REVIEW_HARNESS.md`, built in two stages, each reviewed by the code review agent (`docs/reviews/HARNESS_FIX_1.md`, `HARNESS_FIX_2.md`).

## Why each item got past the process

- The harness plan prescribed the designs the review rejects: checks inside the tools, closures for the tools, a put-back before every run and numbered instructions. Its review asked whether the plan met the brief, not whether it met the code standards.
- The code review was one diff-level pass for correctness bugs, at the end. Nothing asked where each rule lived, what was written twice, or what each call on a failure path did.
- The tests made the model fail, never the backend, so no cleanup call was ever made to fail.
- `docs/CODE_STANDARDS.md` said to avoid defensive code and had nothing on where rules live, one backend client, duplicates, or instructions.

`docs/PROCESS.md` ("Reviewing" and "Improving with every review") and rules 4 and 8 to 13 in `docs/CODE_STANDARDS.md` now cover each of these.

## Stage 1: the backend owns the rules (items 4, 5, 7)

- `start_run_screening` starts an application in a run: one at a time, and the cap, refused with 409. `start_screening` starts one alone, outside any run.
- `update_todos` refuses more applications than the cap, an unknown id, and `left_for_recruiter` for an application that has not failed `MAX_ATTEMPTS` times.
- `finish_run` fails only this run's in-progress applications, so a screen started alone in another terminal is never touched.
- A run lists what it `started` and what it should still screen (`to_screen`). `get_run` reads it, and `Application.max_attempts` gives the limit.
- `db.connection()` takes the write lock first (`BEGIN IMMEDIATE`), so every check-then-write is atomic.
- `screen.md` and `queue.md` give the goal, what to work from and what done looks like.

## Stage 2: the agent (items 1, 2, 3, 6)

- `agent/api.py` is the one backend client: one function per operation, raising `Refused` on a refusal.
- `agent/tools.py` holds all nine tools, module-level, with run state passed through `context_schema` and `ToolRuntime`. The tools check no rules.
- `agent/feedback.py` is the one place a refusal or a malformed call becomes text, and it lists the tools for an unknown one.
- `agent/screener.py` is the harness, with three guards: around the start, around the work, and around settling. Settling fails the attempt first, as one atomic call, tried twice.
- `agent/main.py` runs the queue. It has no put-back; the missed check reads `to_screen`.
- Tests on a stub model cover each failure path, each in a state where the failure does harm.
