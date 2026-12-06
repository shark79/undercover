# Getting ready for harder applications

From the head of human resources, with our Tech team.

## Where we're heading

Our applications are going to get harder to screen. Decisions follow the screening rubric as well as the job description, and over the coming months we expect bigger resumes, more rules to weigh and more to look up, and maybe applications for roles with their own rubric and job description. We want the ResumeScreener Agent to grow into that work: taking on longer tasks, working through them on its own, and dealing with problems without someone stepping in.

In the pilot (`docs/STATUS.md`), our code does much of the organizing. It feeds the agent one application at a time and gives it both screening documents whole every time, and an application that fails partway stays stuck in progress. Our model trials also found that smaller models break many of their tool calls, and then repeat the same broken call until the run gives up. We want the agent to organize its own work, and to get its tool calls right or recover from them.

## What we want

1. **One run works the whole queue.** We start the agent once and it works every waiting application, choosing the order itself, then finishes with a short summary for the recruiters. For trials we need a way to start a run capped at a number of applications, with the rest left waiting, so a trial on five applications costs little. We still need to be able to run it on one named application.

2. **A to-do list we can watch.** The agent plans its work as a to-do list and keeps it up to date as it goes, with each item to do, in progress, done or left for a recruiter. The queue page of the dashboard shows the list for the current run, so the team can see what the agent means to do and how far it has got.

3. **A fresh helper for each application.** The agent running the queue hands each application to a subagent that works that one application from a clean start and reports back in a line: the decision and the main reason, or what went wrong. This keeps each application's work focused and stops each step getting more expensive as the run goes on. Every step on an application is still recorded on that application.

4. **The job description and the rubric, looked up the way a recruiter would.** The rubric (`data/screening_rubric.md`) covers things the job description (`data/job_description.md`) does not, such as how to count part-time months, reapplications and which answer wins when two disagree. For each application the agent should find and read the sections of the rubric and the job description it needs, rather than being handed whole documents, and the application page should show what it read. Please update `docs/SPEC.md` to say so.

5. **Problems are put right automatically.** A long run will meet timeouts, errors from the model provider and steps that fail. One bad application must never stop the run or leave an application stuck in progress. An application that fails before it is decided goes back in the queue to be tried again, and an application that fails twice is left for a recruiter. No application is ever decided or released twice. Before it finishes, the agent checks that it has not missed a waiting application within its cap.

6. **The model.** We want DeepSeek V4.1 Flash (`deepseek/deepseek-v4.1-flash` on OpenRouter, with low reasoning effort) as the default, for its balance of accuracy, speed and cost. `MODEL_NAME` still overrides it. We also test on a free local model, `qwen3.5:9b-q4_K_M` on Ollama, already downloaded: `docs/STATUS.md` should give the exact command, with `MODEL_BASE_URL` and a 32k-context version of the model, since Ollama's default context cuts off the rubric.

7. **Instructions we can read.** The instructions page shows the agent's instructions for running the queue and for screening an application. Write them from the job description and the rubric, never from our recruiters' decisions in `data/evals/`.

8. **Simpler tools.** Submitting a screen takes its fields directly (knock-outs, ratings, hold reasons, decision, references and rationale), with no `screen` object wrapped around them. Ratings have one shape in every tool that takes them, so the agent never has to translate between `calculate_score` and the submit step.

9. **The screen's shape is forced where the server can force it.** Our trials found that the same model broke half its tool calls on Ollama and few on vLLM. Where the model server supports structured output (vLLM, Ollama and OpenRouter models that offer it), the agent's final screen is produced with the server forcing it to match the schema, so it cannot come back malformed. Where the server cannot force it, the screen is still checked against the same schema. The plan should say how each server is handled and confirm it with one live application on each.

10. **Mistakes in the process are fed back so the agent can fix them.** When a step fails because of how the agent did it, such as a malformed or missing field, a refused submission or a rule the backend enforces, the agent's next turn gets the exact error and a short example of a correct call, so it can put it right. This is about mistakes in carrying out the screen, never about whether the decision is right: the agent never sees our recruiters' decisions. Two identical failures in a row end the attempt, and the application goes back in the queue, as in 5.

## What stays the same

- The rules in `docs/SPEC.md`: the backend computes the score and checks K4, a rejection waits for a recruiter's sign-off unless the answers fail K4, and nothing is released twice.
- Our tech stack. Build these pieces into our own agent rather than adding another agent framework.
- Tests never call a model, and the code stays simple, as `docs/CODE_STANDARDS.md` asks.

## What done looks like

- `npm run check` is green, with tests on a stub model for each new behavior: the to-do list stored and shown, the cap on a run, a failed application that does not stop the run, a failed application going back in the queue and being tried again, an application that fails twice left for a recruiter, the check for missed applications, the flat submit step, a malformed screen refused with an error and a correct example sent back to the model, and two identical failures ending the attempt.
- After reseeding, a run capped at five applications on the default model works five applications on its own. The dashboard shows the to-do list filling in and being ticked off, and each application's steps, including the sections the agent read. The other applications stay waiting.
- The benchmark (`scripts/benchmark.py`) on the local `qwen3.5:9b` model shows the share of malformed tool calls, next to the pilot's results in `docs/STATUS.md`.
- `docs/SPEC.md`, `docs/TECH_STACK.md` and `docs/STATUS.md` describe the product as it now is.

## Planning

Follow `docs/PROCESS.md`, but write this plan to `docs/PLAN_HARNESS.md` and tick it off there. `docs/PLAN.md` is the pilot's finished plan and stays as it is. For any live run with the real model, reseed first and cap the run at five applications.
