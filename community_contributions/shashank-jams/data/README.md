# Company XYZ seed data

Everything here is invented: the people, the employers and the schools. Amounts are in US dollars.

- `job_description.md`: the role, with an id on every requirement for the agent to cite
- `screening_rubric.md`: the knock-outs, the weighted criteria, the hold reasons and what a screen records
- `applications.json`: the screening queue, 25 applications with the resume as raw text and parsed sections
- `candidates.json`: contact details (personal data) and earlier applications
- `requisitions.json`: the opening, its terms and its screening questions
- `company.json`, `recruiters.json`: settings and the people who sign off rejections
- `knowledge.json`: equivalent skills and facts about employers
- `evals/`: the recruiters' decisions on the queue, the 25 held-out applications with theirs, and the notes on how the data was designed. An agent screening applications must never be shown this folder.
- `security/`, `fairness/`: hidden-instruction cases and fairness pairs, kept apart from the queue
- `inbox/`, `raw/`: what an ATS receives, and the prose the resumes are rendered from
