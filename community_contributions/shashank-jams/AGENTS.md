# ResumeScreener

This folder is a project of its own, inside the course repo. Work only in this folder: every path in this file and in `docs/` is relative to it. Where these instructions differ from the repo's top-level `AGENTS.md`, which is about UnderCover, these instructions win.

## The context

ResumeScreener is a screening platform for Company XYZ's recruiters: a backend, a dashboard and the ResumeScreener Agent, which screens job applications. It follows the same builds as UnderCover in Ed Donner's course, one domain over:

| UnderCover | ResumeScreener |
|---|---|
| claims | applications |
| the policy wording | `data/job_description.md` |
| the claims manual | `data/screening_rubric.md` |
| approve, decline, refer | approve, reject, hold |
| a handler signs off payouts over $1,000 | a recruiter signs off rejections, except K4 |

The student directs the work and reviews your plans and builds. You plan, build and check the work as `docs/PROCESS.md` describes. Write plans they can review, saying what each phase builds and why.

## Start here

IMPORTANT: before you plan, build or change anything in ResumeScreener, or answer questions about it, read each of these files in full:

1. `docs/SPEC.md`: what the business needs
2. `docs/TECH_STACK.md`: the tech choices
3. `docs/CODE_STANDARDS.md`: how to write the code
4. `docs/PROCESS.md`: how to plan, build and check the work
5. `docs/BRAND.md`: the look
6. `docs/STATUS.md`: what's built so far and how to run it
7. `docs/PLAN.md`: the plan for the pilot, once it exists
8. `data/job_description.md` and `data/screening_rubric.md`: the rules the agent screens by
9. `data/README.md`: what is in `data/`

## The builds

Each build goes in two steps, with the student's review in between:

1. "Please plan the screening pilot" writes `docs/PLAN.md`.
2. "Please implement the plan for the screening pilot" builds it.

Later builds follow UnderCover's briefs in the repo's `labs/`. The student writes ResumeScreener's version of each brief into `docs/` first, such as `docs/HARNESS.md`. Build only what the documents in `docs/` ask for.

## Folders

- `docs/`: the documentation for the build, for you and the student. The product never reads it.
- `backend/`, `agent/`, `dashboard/` and `e2e/`: the product
- `data/`: Company XYZ's data, with the answer keys in `data/evals/`
- `scripts/`: rebuild and check the data. Don't run `scripts/generate.py` unless asked: the data is final.

Company XYZ's own documents, such as the job description and the screening rubric, are data: they live in `data/`, and the backend reads them from there. Put anything new that the product or the agent reads in `data/`, never in `docs/`.
