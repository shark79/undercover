# Tech stack

- `backend/`: FastAPI on SQLAlchemy Core: Supabase's Postgres when `DATABASE_URL` is set (every table in the `resumescreener` schema, at most 4 connections; `npm run seed` reseeds it), SQLite otherwise and in every test. The same SQL runs on both. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Releasing a decision to the candidate is a separate operation.
- `agent/`: two agents, reaching applications and their instructions (`backend/instructions/`) only through the backend's API.
  - The queue agent (`agent/main.py`, `run_queue(cap, llm, screener_llm)`), on LangChain's `create_agent`, keeps the run's to-do list and hands each application to the screener. `uv run -m agent [--cap N]` starts a run, first carrying on what a stopped run left.
  - The screener (`agent/screener.py`, `screen_application(id, run_id, llm)`) is a hand-written LangGraph graph (`agent/graph.py`) with a thread per attempt and a step limit of 60. Its state is saved after every step by LangGraph's synchronous Postgres checkpointer (`durability="sync"`, on Supabase; memory otherwise), and it waits for a sign-off with `interrupt()`. `uv run -m agent APP-5001` runs it alone, with no run, or carries it on.
  - The graph's nodes take the place of middleware: the `tools` node's wrapper (`agent/feedback.py`) sends back a failed call's exact error and a correct example, and ends the attempt on the same failure twice; the `agent` node produces the screen with the server forcing its schema (`agent/forced.py`: `with_structured_output`, `json_schema`, strict).
  - The agent's service (`agent/service.py`, FastAPI, `uv run -m agent.service`) is the agent's entry point beside the CLI: the backend calls it after each sign-off, at `RESUMESCREENER_AGENT` (default `http://127.0.0.1:8102`).
  - Langfuse traces each screen, one session per application and thread, when its keys are set.
  - How the screen is forced on each server: OpenRouter models that list `structured_outputs` and any `MODEL_BASE_URL` server (Ollama, vLLM) are forced; otherwise, or if the server rejects it, the model's own `submit_screen` arguments are checked against the same schema.
  - The model is `openai/gpt-6-luna` on OpenRouter with medium reasoning effort by default, or `MODEL_NAME` if set; `MODEL_BASE_URL` (and `MODEL_API_KEY`) point it at another OpenAI-compatible server. Every model call has a 120-second read timeout and up to 5 retries.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in this folder's `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in the repo's `.env`, which the code finds by looking up from this folder. `DATABASE_URL` (Supabase's session pooler) and the Langfuse keys are there too. The backend runs on port 8100, the dashboard on port 5273 and the agent's service on 8102, so ResumeScreener and UnderCover can run side by side.
