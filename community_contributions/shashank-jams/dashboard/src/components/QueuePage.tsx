import { listApplications } from "../api";
import { formatScore, statusLabels } from "../format";
import type { Status } from "../types";
import { useLoad } from "../useLoad";
import { ErrorMessage } from "./ErrorMessage";
import { DecisionBadge, StatusBadge } from "./StatusBadge";

const statuses = Object.keys(statusLabels) as Status[];

export function QueuePage() {
  const { data, error } = useLoad(listApplications, "queue");
  if (error) return <ErrorMessage message={error} />;
  if (!data) return <p>Loading the queue</p>;

  return (
    <>
      <h1>Queue</h1>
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
