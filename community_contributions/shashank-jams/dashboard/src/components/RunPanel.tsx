import { formatCost, formatSeconds, runStatusLabels } from "../format";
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
        <span className="muted">
          Model cost{" "}
          <span className="mono" data-testid="run-cost">
            {formatCost(run.cost)}
          </span>
        </span>
        <span className="muted">
          Time{" "}
          <span className="mono" data-testid="run-seconds">
            {formatSeconds(run.seconds)}
          </span>
        </span>
        <span className="mono" role="status">
          {runStatusLabels[run.status]}
        </span>
      </div>
      {run.applications.length > 0 && (
        <table className="run-applications">
          <thead>
            <tr>
              <th>Application</th>
              <th>Status</th>
              <th className="num">Model cost</th>
              <th className="num">Time</th>
            </tr>
          </thead>
          <tbody>
            {run.applications.map((a) => (
              <tr key={a.application_id}>
                <td>
                  <a
                    className="mono"
                    href={`#/applications/${a.application_id}`}
                  >
                    {a.application_id}
                  </a>
                </td>
                <td data-testid="run-application-status">
                  <StatusBadge status={a.status} />
                </td>
                <td className="mono num" data-testid="run-application-cost">
                  {formatCost(a.cost)}
                </td>
                <td className="mono num" data-testid="run-application-seconds">
                  {formatSeconds(a.seconds)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {run.summary && (
        <>
          <h3>Summary</h3>
          <p className="text">{run.summary}</p>
        </>
      )}
    </section>
  );
}
