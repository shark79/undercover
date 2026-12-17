import { runStatusLabels } from "../format";
import type { Run } from "../types";
import { StatusBadge } from "./StatusBadge";

export function RunPanel({ run }: Readonly<{ run: Run | null }>) {
  if (!run)
    return (
      <section className="panel run-panel">
        <h2>Dispatch</h2>
        <p>No dispatch yet</p>
      </section>
    );
  return (
    <section className="panel run-panel" aria-labelledby="run-heading">
      <div className="run-head">
        <h2 id="run-heading">Dispatch {run.number}</h2>
        <span className="muted">{run.at_once} at once</span>
        <span className="mono" role="status">
          {runStatusLabels[run.status]}
        </span>
      </div>
      <ul className="plain run-applications">
        {run.applications.map((a) => (
          <li key={a.application_id} className="run-application">
            <a className="mono" href={`#/applications/${a.application_id}`}>
              {a.application_id}
            </a>
            <span data-testid="run-application-status">
              <StatusBadge status={a.status} />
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
