# ResumeScreener

ResumeScreener is a screening platform for Company XYZ's recruiters: a backend, a dashboard and the ResumeScreener Agent, which screens job applications. It follows the same builds as UnderCover, one domain over: applications in place of claims, the job description in place of the policy wording, the screening rubric in place of the claims manual, and a recruiter's sign-off on rejections in place of a handler's sign-off on payouts over $1,000.

## Start here

Before you plan, build or change anything in ResumeScreener, or answer questions about it, read each of these files in full:

1. `sj-docs/SPEC.md`: what the business needs
2. `sj-docs/TECH_STACK.md`: the tech choices
3. `sj-docs/CODE_STANDARDS.md`: how to write the code
4. `sj-docs/PROCESS.md`: how to plan, build and check the work
5. `sj-docs/BRAND.md`: the look
6. `sj-docs/STATUS.md`: what's built so far and how to run it
7. `sj-docs/PLAN.md`: the plan for the pilot, once it exists
8. `sj-docs/job_description.md` and `sj-docs/screening_rubric.md`: the rules the agent screens by
9. `sj-docs/DATA_SPEC.md`: what is in `sj-data/` and how it was made

## The builds

Each build goes in two steps, with a review in between, as in UnderCover:

1. "Please plan the screening pilot, following sj-docs/README.md" writes `sj-docs/PLAN.md`.
2. "Please implement the plan for the screening pilot" builds it.

Later builds follow UnderCover's briefs in `labs/`. Write ResumeScreener's own version of each brief into `sj-docs/` first, such as `sj-docs/HARNESS.md`, then plan it into `sj-docs/PLAN_HARNESS.md`.

## Where things live

| UnderCover | ResumeScreener |
|---|---|
| `docs/` | `sj-docs/` |
| `data/` | `sj-data/` |
| `backend/`, `agent/`, `dashboard/`, `e2e/` | `screener/backend/`, `screener/agent/`, `screener/dashboard/`, `screener/e2e/` |
| `npm run dev`, `npm run check` | `npm run sj:dev`, `npm run sj:check` |
