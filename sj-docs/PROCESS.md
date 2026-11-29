# Process

`uv sync` and `npm install` at the repo root install everything, including a git pre-commit hook. `npm run sj:dev` starts the ResumeScreener backend and dashboard.

`npm run sj:check` runs every check on `screener/`:

- Python: ruff (lint and format), pyright, and pytest with 80% coverage
- TypeScript: ESLint, Prettier, tsc, and vitest with 80% coverage
- Playwright end-to-end tests

The pre-commit hook runs the format, lint, type and unit test checks on every commit.

## Planning

When asked to plan, as in "Please plan the screening pilot", write the plan to `sj-docs/PLAN.md` and write no code.

- Split the work into phases, usually 5 or 6, each building on the last.
- Give each phase detailed success criteria that you can verify yourself: tests that pass, commands and their output, API calls and their responses, and pages you check in the browser with the Playwright MCP server. Write each one as a checkbox.
- Then stop and wait until you are asked to implement the plan.

## Implementing

When asked to implement the plan, as in "Please implement the plan for the screening pilot", build every phase in order without stopping. For each phase:

1. Build it, with tests.
2. Check every success criterion and fix whatever fails.
3. Tick off its criteria in `sj-docs/PLAN.md` and update `sj-docs/STATUS.md`.
4. Commit. The pre-commit hook runs the checks; if it fails, fix the problem and commit again.

When the last phase is done, run `npm run sj:check` and report the results.

## Rules

- Add tests with each change. Tests never call a model; use a stub model.
- Outside a plan, commit each change once you have checked it.
- Run `npm run sj:check` before you hand work over.
- Never use `git commit --no-verify`.
- Never lower a threshold, turn off a rule or exclude a file to get a green run. If a rule looks wrong, stop and ask.
- Keep `sj-docs/STATUS.md` up to date.
- Never push.
- Don't open `sj-data/evals/` unless you're asked to.
- Leave UnderCover's `backend/`, `agent/`, `dashboard/` and `e2e/` as they are. `npm run check` must still pass.
- Everything must work on Windows: write `package.json` scripts as `uv run` commands or `.mjs` files.
