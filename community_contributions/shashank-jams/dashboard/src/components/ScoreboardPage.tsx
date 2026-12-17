import { useCallback, useEffect, useState } from "react";
import { listEvaluations } from "../api";
import type { Evaluation } from "../types";
import { usePoll } from "../usePoll";
import { useStartedAfter } from "../useStartedAfter";
import { ErrorMessage } from "./ErrorMessage";
import { EvaluationFacts } from "./EvaluationFacts";
import { StartEvaluationForm } from "./StartEvaluationForm";

export function ScoreboardPage() {
  const [data, setData] = useState<Evaluation[]>();
  const [error, setError] = useState<string>();
  const started = useStartedAfter(data && (data[0]?.run_id ?? null));

  const refresh = useCallback(
    () =>
      listEvaluations()
        .then(setData)
        .catch((e: unknown) => {
          setError(e instanceof Error ? e.message : String(e));
        }),
    [],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  usePoll(
    refresh,
    data?.some((e) => e.status === "running") === true || started.pending,
  );

  if (error) return <ErrorMessage message={error} />;
  if (!data) return <p>Loading the scoreboard</p>;

  return (
    <>
      <div className="queue-head">
        <h1>Scoreboard</h1>
        <StartEvaluationForm
          onStarted={() => {
            started.markStarted();
            void refresh();
          }}
        />
      </div>
      {started.gaveUp && (
        <ErrorMessage message="The evaluation hasn't appeared yet; see the agent's log." />
      )}
      {data.length === 0 && (
        <section className="panel">
          <p>No evaluation yet</p>
        </section>
      )}
      {data.map((evaluation) => (
        <section
          key={evaluation.run_id}
          className="panel evaluation"
          data-testid={`evaluation-${evaluation.run_id}`}
        >
          <h2>
            <a href={`#/scoreboard/${evaluation.run_id}`}>
              Evaluation {evaluation.number}
            </a>
          </h2>
          <EvaluationFacts evaluation={evaluation} />
        </section>
      ))}
    </>
  );
}
