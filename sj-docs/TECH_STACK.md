# Tech stack

ResumeScreener lives in `screener/`, beside UnderCover, and shares the repo's Python and Node setup.

- `screener/backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Releasing a decision to the candidate is a separate operation.
- `screener/agent/`: LangChain's `create_agent` on OpenRouter, with one entry point that takes an application id and a thread id. It reaches applications and its instructions only through the backend's API. It uses `openai/gpt-6-luna` with low reasoning effort by default, or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`.
- `screener/dashboard/`: React, Vite and TypeScript.
- `screener/e2e/`: Playwright tests.
- `sj-data/`: the business data the backend starts from. The agent never sees `sj-data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`. The backend runs on port 8100 and the dashboard on port 5273, so ResumeScreener and UnderCover can run side by side.
