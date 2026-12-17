import { useCallback, useEffect, useState } from "react";
import { getEvaluation } from "../api";
import {
  formatCost,
  formatMoney,
  formatOptionalSeconds,
  formatScore,
  missLabels,
} from "../format";
import type { EvaluationDetail, EvaluationRow } from "../types";
import { usePoll } from "../usePoll";
import { ErrorMessage } from "./ErrorMessage";
import { EvaluationFacts } from "./EvaluationFacts";
import { DecisionBadge } from "./StatusBadge";

function Row({ row }: Readonly<{ row: EvaluationRow }>) {
  const missed = row.misses.length > 0;
  return (
    <tr
      className={missed ? "miss" : undefined}
      data-testid={`row-${row.application_id}`}
    >
      <td>
        <a className="mono" href={`#/applications/${row.application_id}`}>
          {row.application_id}
        </a>
      </td>
      <td className="mono">{row.original_id}</td>
      <td data-testid="recruiter">
        <DecisionBadge decision={row.recruiter_decision} />
      </td>
      <td data-testid="agent">
        {row.agent_decision ? (
          <DecisionBadge decision={row.agent_decision} />
        ) : (
          <span className="muted">No decision</span>
        )}
      </td>
      <td className="mono num" data-testid="row-score">
        {row.score === null ? "" : formatScore(row.score)}
      </td>
      <td>
        {missed && (
          <span data-testid="misses">
            {row.misses.map((m) => missLabels[m] ?? m).join(", ")}
          </span>
        )}
      </td>
      <td className="mono num" data-testid="row-mistake-cost">
        {formatMoney(row.mistake_cost)}
      </td>
      <td className="mono num" data-testid="row-cost">
        {formatCost(row.cost)}
      </td>
      <td className="mono num" data-testid="row-seconds">
        {formatOptionalSeconds(row.seconds)}
      </td>
    </tr>
  );
}

export function EvaluationPage({ id }: Readonly<{ id: string }>) {
  const [data, setData] = useState<EvaluationDetail>();
  const [error, setError] = useState<string>();

  const refresh = useCallback(
    () =>
      getEvaluation(id)
        .then(setData)
        .catch((e: unknown) => {
          setError(e instanceof Error ? e.message : String(e));
        }),
    [id],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  usePoll(refresh, data?.status === "running");

  if (error) return <ErrorMessage message={error} />;
  if (!data) return <p>Loading the evaluation</p>;

  return (
    <>
      <p>
        <a href="#/scoreboard">Back to the scoreboard</a>
      </p>
      <h1>Evaluation {data.number}</h1>
      <section className="panel evaluation">
        <EvaluationFacts evaluation={data} />
      </section>
      <section className="panel evaluation">
        <table>
          <thead>
            <tr>
              <th>Application</th>
              <th>Original</th>
              <th>Recruiter</th>
              <th>Agent</th>
              <th className="num">Score</th>
              <th>Missed</th>
              <th className="num">Cost of mistake</th>
              <th className="num">Model cost</th>
              <th className="num">Time</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => (
              <Row key={row.application_id} row={row} />
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
