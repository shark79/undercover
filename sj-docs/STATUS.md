# Status

A hello-world skeleton with every check in place, the same starting point as UnderCover's Week 1 Day 3:

- `screener/backend/`: one route, `GET /api/health`, on port 8100
- `screener/agent/`: the entry point `run(application_id, thread_id)`, with one tool that calls the health route
- `screener/dashboard/`: one page that shows whether the backend is up, on port 5273
- `screener/e2e/`: one test of that page

The data is ready in `sj-data/` (25 queue, 25 held out, 3 security, 2 fairness pairs), rebuilt and checked by `sj-scripts/`. Nothing of the screening product is built yet.

Run it: `npm run sj:dev`. Check it: `npm run sj:check`. Update this file as you build.
