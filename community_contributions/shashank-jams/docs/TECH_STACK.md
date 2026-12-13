# Tech stack

- `backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Releasing a decision to the candidate is a separate operation.
- `agent/`: two agents on LangChain's `create_agent`, reaching applications and their instructions (`backend/instructions/`) only through the backend's API.
  - The queue agent (`agent/main.py`, `run_queue(cap, llm, screener_llm)`) keeps the run's to-do list and hands each application to the screener. `uv run -m agent [--cap N]` starts a run.
  - The screener (`agent/screener.py`, `screen_application(id, run_id, llm)`) is a fresh agent per application, with a step limit of 60. `uv run -m agent APP-5001` runs it alone, with no run.
  - LangChain middleware: `agent/feedback.py` (`wrap_tool_call`) sends back a failed call's exact error and a correct example, and ends the attempt on the same failure twice; `agent/forced.py` (`wrap_model_call`) produces the screen with the server forcing its schema (`with_structured_output`, `json_schema`, strict).
  - How the screen is forced on each server: OpenRouter models that list `structured_outputs` and any `MODEL_BASE_URL` server (Ollama, vLLM) are forced; otherwise, or if the server rejects it, the model's own `submit_screen` arguments are checked against the same schema.
  - The model is `deepseek/deepseek-v4.1-flash` on OpenRouter with low reasoning effort by default, or `MODEL_NAME` if set; `MODEL_BASE_URL` (and `MODEL_API_KEY`) point it at another OpenAI-compatible server. Every model call has a 120-second read timeout and up to 5 retries.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in this folder's `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in the repo's `.env`, which the code finds by looking up from this folder. The backend runs on port 8100 and the dashboard on port 5273, so ResumeScreener and UnderCover can run side by side.
