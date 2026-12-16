# Plan: the months tool in the product

The Week 2 Day 1 lab (`WEEK2DAY1.md`) showed that counting K1 and K2 months in code, from roles the model labels, removes the arithmetic misses (years-only dates above all), and that what is left are labelling mistakes. This plan moves the counting into the product. The screener labels each role on the resume, the backend counts the months by rubric section 3, and the backend refuses a screen whose K1 or K2 disagrees with the count. The dashboard shows the count, role by role, so a recruiter can check the labels: the lab found that this is where mistakes now come from.

## Why this design

- **The counting rule is a business rule, so it lives in the backend** (`docs/CODE_STANDARDS.md` rule 8). The lab's `labs/week2day1_months.py` moves to `backend/months.py`, and the lab imports it from there, so the rule is written once (rule 10).
- **The backend checks K1 and K2 against the count, the way it already checks K4 against the answers.** A count is stored for each application, and `submit_screen` refuses a screen with no count, or whose K1 or K2 differs from it. If the agent's prompt only asked it to use the tool, that would leave a deterministic rule checked only in a prompt.
- **The model still judges the labels:** each role's kind, whether it is engineering (K1), and whether it shipped AI or ML to real users (K2). That is judgement the backend cannot check.
- **Missing dates:** the rubric makes a knock-out that missing dates leave unjudgeable a hold, not a reject. So a role's start or end may be null. A role with one date missing is sure of only its known month on the shortest count. With no end it can run at most to the application date, so the longest count still has a bound. With no start its length is open, so a knock-out that its sure months don't reach is unclear. A knock-out is unclear only when the known bounds still allow both a pass and a fail. The backend already makes an unclear knock-out a hold.
- **The count is stored, not only returned,** so it becomes part of the record a recruiter reviews. The agent may count again, for example after a refusal, and the latest count is the one that stands. Counting needs the application in progress: only the screener working on it can count.

## Where each rule is enforced

| Rule | Where |
|---|---|
| Months by rubric section 3 (overlaps once, weights, "present", years-only dates, missing dates) | `backend/months.py`, `count_months` |
| A count needs the application in progress | `calculate_months` endpoint, `require_status` |
| A screen needs a count, and K1 and K2 must equal it | `submit_screen`'s `refusal` |
| An unclear knock-out is a hold | `refusal`, unchanged |
| A failed attempt leaves no count; each attempt counts afresh | `db.fail_attempt` |
| Role labels (kind, engineering, AI shipped) | the screener's judgement, shown on the dashboard |

## Failures that must not spread

One bad application never stops the run. The new call on the screener's path is the `calculate_months` tool, which calls `POST /api/applications/{id}/months`:
- **A refusal** (422 for malformed roles, 409 when not in progress) raises `Refused`. The feedback middleware turns it into text for the model, and the same failure twice ends the attempt through the existing guard.
- **The backend down** raises inside the agent's work. The existing guard around the work fails the attempt, and the run goes on.
- **A screen refused for its K1 or K2** goes back to the model through the same feedback path.

No new guard is needed. Each case gets a stub-model test.

## Phase 1: the backend counts and checks the months

- `git mv labs/week2day1_months.py backend/months.py`, and `labs/test_week2day1_months.py` to `backend/tests/test_months.py`.
- `Role`, `Count` and the request and record shapes move to `backend/schemas.py`. `Role.start` and `Role.end` may be null for a missing date, and `Count.longest` is null when a missing start leaves it open.
- `POST /api/applications/{id}/months`, `operation_id="calculate_months"`, takes `{roles}`. It counts from the application's `submitted_on`, stores `{roles, K1, K2}` in a new `months` table (one row per application, replaced on a recount) and returns it. It is refused with 409 unless the application is in progress.
- `submit_screen` refuses, with 422, a screen with no count ("K1 and K2 have no months count yet; count the months first"), and one whose K1 or K2 differs from the count ("K1 is fail from the months count, not pass").
- `Application.months` returns the stored count, or null.
- The lab notebook imports from `backend`. `pyproject.toml`'s test and lint paths follow the move. `WEEK2DAY1.md` links to `backend/months.py`.

Success criteria:
- [x] The lab's 11 tests pass from `backend/tests/test_months.py`.
- [x] New tests: a missing start leaves a knock-out unclear when its sure months don't reach it, with `longest` null; a missing date doesn't matter when the dated roles pass; a missing end that can't reach the threshold even running to the application date is a fail; one that could reach it is unclear; a role's one known month counts for sure; a failed attempt leaves no count.
- [x] Endpoint tests: a count is stored and returned on the application; a recount replaces it; a count on a waiting application is 409; a malformed role (a date as "Feb 2024") is 422.
- [x] Submit tests: no count is refused with 422; a K1 or K2 that differs from the count is refused with 422 and the reason; a matching screen is accepted. Every existing screening test still passes, with a count taken first.
- [x] An existing database gains the `months` table on start, with no reseed (`CREATE TABLE IF NOT EXISTS`).
- [x] `uv run pytest`, ruff and pyright are green.

## Phase 2: the screener's `calculate_months` tool

- `agent/api.py`: `calculate_months(application_id, roles)`.
- `agent/tools.py`: the `calculate_months(roles, runtime)` tool takes the application from `runtime.context`, like the other screener tools, and returns the K1 and K2 counts. It joins `SCREENER_TOOLS` (7 tools) and gets a `TOOL_EXAMPLES` entry.
- `backend/instructions/screen.md`: one line under "Work from": the months for K1 and K2 come from `calculate_months`, given every dated or undated entry on the resume. Nothing about how the backend checks them; the existing line already says it checks the knock-outs.
- The stub scripts (`agent/tests/stubs.py`, `scripts/test_benchmark.py`) count before they submit.

Success criteria:
- [x] A stub-model screen calls `calculate_months`, and the stored count and the screen are on the application.
- [x] A stub-model screen that submits a K1 differing from the count gets the backend's reason as feedback, corrects it, and is accepted.
- [x] A stub-model `calculate_months` with a malformed role gets the error and a correct example back, and the attempt goes on. The same failure twice ends the attempt, the application goes back to waiting, and a run carries on to the next application.
- [x] `calculate_months` with the backend down fails the attempt and does not stop the run (stub model, backend call made to raise).
- [x] `uv run pytest` green, coverage at least 80%.

## Phase 3: the dashboard shows the count

- `dashboard/src/types.ts`: `months` on `Application`.
- A `MonthsPanel` on the application page. For K1 and K2 it shows the months against the threshold and the result, or the range when unclear, and the calculation lines, so a recruiter can check each role's label. It shows nothing when there is no count.
- One Playwright check sees the panel (`e2e/api.ts`'s `playAgent` already counts before it submits, from phases 1 and 2).
- `docs/STATUS.md` updated: ten tools, seven of them the screener's. (`docs/TECH_STACK.md` names no tools, so it needs nothing.)

Success criteria:
- [x] vitest: the panel shows the months, threshold and result for a pass, the range for an unclear knock-out, and nothing with no count.
- [x] Playwright: an application screened through the API shows its months panel.
- [x] `npm run check` green: ruff, pyright, pytest, ESLint, Prettier, tsc, vitest and Playwright.

## Phase 4: live check (paid, after the student's go)

- [ ] On a fresh database, `uv run -m agent APP-5001` on GPT-6 Luna screens with a count stored, and the dashboard shows it. About a cent.
- [ ] `uv run -m agent --cap 5`, then `uv run scripts/evaluate.py`: compared with 4 of 5 before. About $0.05.

Phases 1 and 2 are reviewed and committed together: once the backend refuses a screen with no count, every screen fails until the screener has the tool, so neither phase passes the pre-commit checks alone. `e2e/api.ts`'s count goes in with them too, so the end-to-end tests stay green between the commits.

Each phase is reviewed by the code review agent (`docs/reviews/MONTHS_<n>.md`), with its findings fixed and its process gaps written back, as `docs/PROCESS.md` says.
