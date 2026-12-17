# Trying the durable build by hand

Five things to try on your own: a rejection that waits for a sign-off, the graph's nodes and edges, the traces in Langfuse, the state saved in Supabase, and a crash partway through an application. Each step that runs the agent calls GPT-6 Luna, at about a cent an application.

Run every command from `community_contributions/shashank-jams/`.

## 0. Start clean

1. Stop `npm run dev` if it is running (Ctrl-C in its terminal).
2. `npm run seed` resets the queue on Supabase, and deletes the agent's saved threads with it.
3. `npm run dev` starts three processes: the backend on 8100, the dashboard on http://localhost:5273 and the agent's service on 8102. Its log lines are tagged `[backend]`, `[dashboard]` and `[agent]`.

## 1. A rejection that waits for a recruiter

1. In a second terminal, screen applications alone until one is a rejection that needs a sign-off. In the live check it was APP-5011 (rejected on K1), but the model can differ from run to run:
   ```bash
   uv run -m agent APP-5011
   ```
   The last line says `reject, ..., waiting for sign-off`. If it doesn't, try the next waiting application. Approves, and rejections on K4's answers, are released at once.
2. Open http://localhost:5273/#/applications/APP-5011. It shows "Waiting for sign-off", the sign-off form and no Release button. REC-03 can't sign off.
3. See where the agent stopped. The graph is paused at its `sign_off` node, with everything it worked out saved:
   ```bash
   uv run --env-file ../../.env python -c "
   from agent import api, graph, screener
   app = api.get_application('APP-5011')
   saved = graph.build(None, '').get_state(screener.config_for('APP-5011', app['thread_id'], app['run_id']))
   print('thread', app['thread_id'])
   print('next', saved.next, 'interrupts', [i.value for i in saved.interrupts])
   print(len(saved.values['messages']), 'messages saved')"
   ```
4. Choose REC-01 and click "Sign off". The status turns to "In progress" with "The agent releases it next". Within a few seconds it shows "Released" and "Signed off by REC-01 Avery Chen". The `[agent]` log shows the `POST .../resume` with `202 Accepted`, then the released line.
5. To see the agent pick a sign-off up later instead, stop `npm run dev`, sign off on a second waiting rejection with `curl -X POST localhost:8100/api/applications/APP-50xx/sign-off -H "Content-Type: application/json" -d '{"recruiter_id":"REC-01"}'`, and start the backend only (`npm run dev:backend`). Then `uv run -m agent --cap 1` releases it before it starts its own run.

## 2. The graph's nodes and edges

```bash
uv run python -c "from agent import graph; print(graph.build(None, '').get_graph().draw_mermaid())"
```

Paste the output into https://mermaid.live to see the picture. In a notebook, `display(Image(graph.build(None, '').get_graph().draw_mermaid_png()))` draws it, as in the course lab. The graph has these nodes:

- `agent`: the model's turn.
- `tools`: the six screener tools.
- `route`: reads the application's status once a screen is accepted.
- `sign_off`: waits at `interrupt()`.
- `release`: releases the decision.

The dotted edges are the conditional ones. The code is in `agent/graph.py`.

## 3. The traces in Langfuse

1. Open your Langfuse project, then **Sessions**.
2. Each attempt is one session named `<application id>-<thread id>`, such as `APP-5011-c702d0…`. The thread id is in the application's first step, "Started screening, thread …".
3. For the signed-off rejection, the session has two traces, both named `screen APP-5011`:
   - **The screen.** It has each model call, each tool call and the forced screen, up to the pause.
   - **The resume after the sign-off.** It shows `sign_off` and `release`, with no model call.
4. For a crashed and carried-on application (section 5), the work before and after the crash sits in the same session. Traces still being sent when the process was killed may be lost.

## 4. The state saved in Supabase

In the Supabase dashboard, open the **Table Editor**, then choose the `resumescreener` schema:

- **The product's tables:** `applications` (with `status`, `thread_id` and `run_id`), `screens`, `months`, `steps`, `sign_offs` and `runs`.
- **LangGraph's tables:**
  - `checkpoints` holds one row per saved step of each thread, with the thread id in `thread_id`.
  - `checkpoint_writes` holds the writes of a step in progress, including the pending interrupt.
  - `checkpoint_blobs` holds the stored messages.

In the **SQL Editor**, use the thread id from section 1:

```sql
SELECT checkpoint_id, metadata->>'step' AS step, metadata->>'source' AS source
FROM resumescreener.checkpoints
WHERE thread_id = '<thread id>'
ORDER BY checkpoint_id;
```

Each row is one step. The last row before the sign-off is where the thread paused. From Python, `get_state_history` lists the same steps, newest first:

```bash
uv run --env-file ../../.env python -c "
from agent import graph, screener
for s in graph.build(None, '').get_state_history(screener.config_for('APP-5011', '<thread id>', None)):
    print(s.metadata.get('step'), s.next, len(s.values.get('messages', [])), s.created_at)"
```

## 5. A crash partway through

**A run killed outright:**
1. Start a run: `uv run -m agent --cap 2`.
2. Open the dashboard on APP-5001. Once a few steps show, kill the process: close the terminal, or run `pkill -9 -f "agent --cap 2"` from another one. On Windows, use `taskkill /F` on the `python` process.
3. APP-5001 stays "In progress" on attempt 0, and the run is unfinished. Section 4's query shows its last saved step.
4. Run `uv run -m agent --cap 2` again. Its first line is APP-5001's result. It carried on from the last saved step:
   - on the same thread, with one "Started screening" step;
   - with no new attempt and no error;
   - with one screen.

   The killed run is closed as "The run stopped before it finished; the next run carried on its applications.", and the new run then screens two more.

**A kernel shutdown in a notebook:** in a notebook on the `.venv` kernel, with `npm run dev` running:

```python
import os, sys
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path("..").resolve()          # this folder, from labs/
sys.path.insert(0, str(ROOT))
load_dotenv(override=True)
from agent.screener import screen_alone

screen_alone("APP-5012")
```

1. Restart the kernel while the cell is running. The application stays in progress, with its thread saved in Supabase.
2. Run the cell again. `screen_alone` sees the application in progress and carries it on from the last saved step, rather than starting again.

**Ctrl-C:**
- **Alone:** Ctrl-C on `uv run -m agent APP-50xx` leaves the application in progress. The same command carries it on.
- **In a queue run:** Ctrl-C leaves the run unfinished, but the screen it was on finishes first. The screener runs on the queue agent's tool thread. Use a kill to stop it partway.

**What to expect:** the step that was running when the process died runs again. So its tool calls and section reads can show twice in the steps. Nothing is screened or released twice: the backend counts a repeated screen, count or release as done.
