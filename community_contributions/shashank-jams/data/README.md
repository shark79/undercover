# Company XYZ seed data

Everything here is invented: the people, the employers and the schools. `docs/DATA_SPEC.md` describes every file and how it was made.

- `applications.json`: the screening queue, 25 applications with the resume as raw text and parsed sections
- `candidates.json`: contact details (personal data) and earlier applications
- `requisitions.json`: the opening, its terms and its screening questions
- `company.json`, `recruiters.json`: settings and the people who sign off rejections
- `knowledge.json`: equivalent skills and facts about employers
- `evals/`: the answer keys and the 25 held-out applications. An agent screening applications must never be shown this folder.
- `security/`, `fairness/`: hidden-instruction cases and fairness pairs, kept apart from the queue
- `inbox/`, `raw/`: what an ATS receives, and the hand-written prose the resumes are rendered from
