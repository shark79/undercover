# ResumeScreener

A screening platform for Company XYZ's recruiters, built by following the course's UnderCover builds one domain over: job applications in place of insurance claims.

- `AGENTS.md`: start here, for you and your coding agent
- `docs/`: the spec, tech stack, standards, process, brand and plans
- `data/`: the job description, the screening rubric, 25 applications in the queue, 25 held out, and security and fairness cases, with their answer keys
- `backend/`, `agent/`, `dashboard/`, `e2e/`: the product: the screening pilot and the harness, built (see `docs/STATUS.md`)

## Run it

From this folder:

```
uv sync
npm install
npm run dev      # backend on 8100, dashboard on http://localhost:5273
uv run -m agent  # one run over the waiting queue (or: --cap 5, or APP-5001 alone)
uv run scripts/evaluate.py --tiny   # check the screens against the answer key
npm run check    # every check
```

## Build the pilot

In a coding agent started in this folder: "Please plan the screening pilot", review `docs/PLAN.md`, then "Please implement the plan for the screening pilot".
