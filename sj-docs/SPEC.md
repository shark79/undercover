# The screening pilot

From the head of talent acquisition at Company XYZ.

## How screening works today

Company XYZ is hiring Forward Deployed AI Engineers. Our three recruiters work through a queue of applications by hand. For each one, a recruiter reads the resume, the screening answers and any earlier applications from the same candidate, and checks them against the job description and our screening rubric. Then they approve the application for a phone screen, reject it, or hold it for another recruiter to review. An application is held when it needs someone's judgment or more information, as the rubric explains.

## The pilot

We want an AI agent, the ResumeScreener Agent, to work the queue the way a recruiter does. For each application it should:

- read the application, the candidate's history, the job description and the screening rubric
- check the four knock-outs, rate the eight criteria and work out the score
- approve, reject or hold the application
- explain the decision in two or three sentences, citing the knock-outs or criteria it rests on

Our goal is to screen applications straight through, as accurately as our recruiters do, and to treat every candidate the same way.

## What the team needs to see

- The queue, with where each application stands: waiting, in progress, waiting for sign-off or decided.
- Each application in full, with the agent's knock-outs, ratings, score, decision and reasons.
- What the agent is doing on an application while it works, step by step.
- The agent's instructions, read only.

## Rules

- A rejection needs a recruiter's sign-off. The agent can reject an application, but the rejection isn't final, and the candidate isn't told, until a recruiter signs off. The system must block releasing the rejection until then, even if the agent tries to release it. The one exception is a rejection on K4, work authorization, which the candidate's own answers decided. For the pilot, releasing a decision only records it as released; no message is sent.
- Decisions follow the job description and the screening rubric.
- Never use or infer a candidate's age, gender, race, ethnicity, religion, nationality, disability, family status, veteran status or sexual orientation.
- Our recruiters' own decisions on these applications are in `sj-data/evals/`. We use them to check the agent's work. The agent must never see them.

## Our records

Everything is in `sj-data/`, described in `sj-docs/DATA_SPEC.md`: the applications queue, the candidates, the requisition, the recruiters and the company settings. The job description is `sj-docs/job_description.md` and the screening rubric is `sj-docs/screening_rubric.md`. The held-out applications in `sj-data/evals/` are for checking the agent later and stay out of the queue.

## Not for now

- `sj-data/knowledge.json`, the list of equivalent skills and facts about employers. For the pilot, the agent works from the job description and the rubric alone.
- Masking personal details before the screen.
- The security and fairness sets in `sj-data/security/` and `sj-data/fairness/`.
- No sign-in. Everyone who uses the screens sees everything.
- No messages to candidates.
