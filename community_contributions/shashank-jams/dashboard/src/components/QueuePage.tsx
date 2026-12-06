import { useCallback, useEffect, useState } from "react";
import { getLatestRun, listApplications } from "../api";
import { formatScore, statusLabels } from "../format";
import type { Run, Status, Summary } from "../types";
import { ErrorMessage } from "./ErrorMessage";
import { RunPanel } from "./RunPanel";
import { DecisionBadge, StatusBadge } from "./StatusBadge";

const statuses = Object.keys(statusLabels) as Status[];

const POLL_MS = 2000;

export function QueuePage() {
  const [data, setData] = useState<Summary[]>();
  const [run, setRun] = useState<Run | null>();
  const [error, setError] = useState<string>();

  const refresh = useCallback(
    () =>
      Promise.all([listApplications(), getLatestRun()])
        .then(([apps, latest]) => {
          setData(apps);
          setRun(latest);
        })
        .catch((e: unknown) => {
          setError(e instanceof Error ? e.message : String(e));
        }),
    [],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Poll with no run too, so a page opened before a run starts sees it.
  const polling = run === null || (run !== undefined && !run.finished_at);
  useEffect(() => {
    if (!polling) return;
    const timer = setInterval(() => {
      void refresh();
    }, POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [polling, refresh]);

  if (error) return <ErrorMessage message={error} />;
  if (!data || run === undefined) return <p>Loading the queue</p>;

  return (
    <>
      <h1>Queue</h1>
      <RunPanel run={run} />
      <div className="counts">
        {statuses.map((status) => (
          <div
            key={status}
            className="panel count"
            data-testid={`count-${status}`}
          >
            <span className="mono count-number">
              {data.filter((a) => a.status === status).length}
            </span>
            <span>{statusLabels[status]}</span>
          </div>
        ))}
      </div>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>Application</th>
              <th>Submitted</th>
              <th>Status</th>
              <th>Decision</th>
              <th className="num">Score</th>
            </tr>
          </thead>
          <tbody>
            {data.map((a) => (
              <tr key={a.application_id}>
                <td>
                  <a
                    className="mono"
                    href={`#/applications/${a.application_id}`}
                  >
                    {a.application_id}
                  </a>
                </td>
                <td className="mono">{a.submitted_on}</td>
                <td>
                  <StatusBadge status={a.status} />
                </td>
                <td>
                  {a.decision ? <DecisionBadge decision={a.decision} /> : null}
                </td>
                <td className="mono num">
                  {a.score === null ? "" : formatScore(a.score)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
