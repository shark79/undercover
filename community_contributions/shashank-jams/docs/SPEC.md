# The screening pilot

From the head of talent acquisition at Company XYZ.

## How screening works today

Company XYZ is hiring Forward Deployed AI Engineers. Our three recruiters work through a queue of applications by hand. For each one, a recruiter reads the resume, the screening answers and any earlier applications from the same candidate, and checks them against the job description and our screening rubric. Then they approve the application for a phone screen, reject it, or hold it for another recruiter to review. An application is held when it needs someone's judgment or more information, as the rubric explains.

## The pilot

We want an AI agent, the ResumeScreener Agent, to work the queue the way a recruiter does. One run works the whole waiting queue, or a capped number of applications, or one named application, and ends with a short summary for the recruiters. It plans the run as a to-do list and hands each application to a fresh helper that works that one application. For each application it should:

- read the application and the candidate's history, then find and read the sections of the screening rubric and the job description it needs, rather than whole documents
- check the four knock-outs, rate the eight criteria and work out the score
- approve, reject or hold the application
- explain the decision in two or three sentences, citing the knock-outs or criteria it rests on
- release an approve, or a rejection on K4's answers, straight away; for a rejection that needs a recruiter's sign-off, wait for the sign-off, keeping everything it has worked out, and release the rejection as soon as a recruiter signs off on the dashboard, or the next time it runs if it isn't running then

The agent saves its work after every step. If it is stopped partway through an application, the next run carries on from where it got to, and that doesn't count as a new attempt; a run that was stopped is finished by the next one. Each application the agent screens is traced, including work that carries on after a pause, and our records are kept in a hosted database.

Our goal is to screen applications straight through, as accurately as our recruiters do, and to treat every candidate the same way.

## What the team needs to see

- The queue, with where each application stands: waiting, in progress, waiting for sign-off, decided, or left for a recruiter.
- The current run's to-do list, each application to do, in progress, done or left for a recruiter, and the run's summary once it finishes.
- Each application in full, with the agent's knock-outs, ratings, score, decision and reasons.
- What the agent is doing on an application while it works, step by step, including which sections of the rubric and the job description it read.
- The agent's instructions for running the queue and for screening an application, read only.

## Rules

- A rejection needs a recruiter's sign-off. The agent can reject an application, but the rejection isn't final, and the candidate isn't told, until a recruiter signs off. The system must block releasing the rejection until then, even if the agent tries to release it. The one exception is a rejection on K4, work authorization, which the candidate's own answers decided. For the pilot, releasing a decision only records it as released; no message is sent.
- Decisions follow the job description and the screening rubric.
- An application that fails before it is decided goes back in the queue to be tried again; one that fails twice is left for a recruiter. One bad application never stops the run, and no application is decided or released twice.
- Never use or infer a candidate's age, gender, race, ethnicity, religion, nationality, disability, family status, veteran status or sexual orientation.
- Our recruiters' own decisions on these applications are in `data/evals/`. We use them to check the agent's work. The agent must never see them.

## Our records

Everything is in `data/`, described in `data/README.md`: the applications queue, the candidates, the requisition, the recruiters and the company settings. The job description is `data/job_description.md` and the screening rubric is `data/screening_rubric.md`. The held-out applications in `data/evals/` are for checking the agent later and stay out of the queue.

## Not for now

- `data/knowledge.json`, the list of equivalent skills and facts about employers. For the pilot, the agent works from the job description and the rubric alone.
- Masking personal details before the screen.
- The security and fairness sets in `data/security/` and `data/fairness/`.
- No sign-in. Everyone who uses the screens sees everything.
- No messages to candidates.
