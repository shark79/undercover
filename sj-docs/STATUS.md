# Status

The data and the documents are in place. Nothing of the ResumeScreener product is built yet.

- `sj-docs/`: the job description, the screening rubric, the data spec and these documents
- `sj-data/`: 25 applications in the queue, 25 held out, 3 security cases and 2 fairness pairs, with their candidates, the requisition, the recruiters, the company settings and the answer keys
- `sj-scripts/`: `generate.py`, `extract.py` and `check.py`, which rebuild and check the data. `uv run sj-scripts/check.py` passes on all 57 applications.
- `screener/`: not created yet

Update this file as you build.
