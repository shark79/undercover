import { todoLabels } from "../format";
import type { Run } from "../types";

export function RunPanel({ run }: Readonly<{ run: Run | null }>) {
  if (!run)
    return (
      <section className="panel run-panel">
        <h2>Run</h2>
        <p>No run yet</p>
      </section>
    );
  const done = run.todos.filter((t) => t.state === "done").length;
  return (
    <section className="panel run-panel" aria-labelledby="run-heading">
      <div className="run-head">
        <h2 id="run-heading">Run</h2>
        <span className="muted">Cap of {run.cap} applications</span>
        <span className="mono" role="status">
          {done} of {run.todos.length} done
        </span>
      </div>
      <ul className="plain todos">
        {run.todos.map((t) => (
          <li key={t.application_id} className="todo">
            <a className="mono" href={`#/applications/${t.application_id}`}>
              {t.application_id}
            </a>
            <span className={`todo-state ${t.state}`} data-testid="todo-state">
              {todoLabels[t.state]}
            </span>
          </li>
        ))}
      </ul>
      {run.summary && (
        <>
          <h3>Summary</h3>
          <p className="text">{run.summary}</p>
        </>
      )}
    </section>
  );
}
