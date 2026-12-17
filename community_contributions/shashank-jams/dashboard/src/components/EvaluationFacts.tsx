import {
  formatCost,
  formatMoney,
  formatOptionalSeconds,
  formatPercent,
  runStatusLabels,
  setLabels,
} from "../format";
import type { Evaluation, Measures } from "../types";

const measureRows: [keyof Measures, string, (m: Measures) => string][] = [
  [
    "decision_accuracy",
    "Decision accuracy (undecided counts as hold)",
    (m) => formatPercent(m.decision_accuracy),
  ],
  ["accuracy", "Accuracy", (m) => formatPercent(m.accuracy)],
  ["mistake_cost", "Cost of mistakes", (m) => formatMoney(m.mistake_cost)],
  [
    "straight_through",
    "Straight-through rate",
    (m) => formatPercent(m.straight_through),
  ],
  ["cost", "Model cost", (m) => formatCost(m.cost)],
  [
    "cost_per_application",
    "Model cost per application (all copies)",
    (m) => formatCost(m.cost_per_application),
  ],
  [
    "seconds",
    "Seconds, first start to last finish",
    (m) => formatOptionalSeconds(m.seconds),
  ],
  [
    "slowest",
    "Slowest application (worked)",
    (m) => formatOptionalSeconds(m.slowest),
  ],
  [
    "seconds_per_application",
    "Seconds per application (worked)",
    (m) => formatOptionalSeconds(m.seconds_per_application),
  ],
  ["failed_attempts", "Failed attempts", (m) => String(m.failed_attempts)],
  ["parked", "Parked", (m) => String(m.parked)],
  ["forced", "Screens forced", (m) => String(m.forced)],
  ["checked", "Screens checked", (m) => String(m.checked)],
];

function Fact({
  id,
  label,
  value,
}: Readonly<{ id: string; label: string; value: string }>) {
  return (
    <div>
      <dt className="muted">{label}</dt>
      <dd className="mono" data-testid={id}>
        {value}
      </dd>
    </div>
  );
}

export function EvaluationFacts({
  evaluation,
}: Readonly<{ evaluation: Evaluation }>) {
  const { measures } = evaluation;
  const set = evaluation.set ? setLabels[evaluation.set] : "";
  return (
    <dl className="facts">
      <Fact
        id="set"
        label="Set"
        value={evaluation.tiny ? `${set}, tiny` : set}
      />
      <Fact id="at-once" label="At once" value={String(evaluation.at_once)} />
      <Fact id="model" label="Model" value={evaluation.model} />
      <Fact id="effort" label="Effort" value={evaluation.effort} />
      <Fact
        id="status"
        label="Status"
        value={runStatusLabels[evaluation.status]}
      />
      {measureRows.map(([key, label, format]) => (
        <Fact key={key} id={key} label={label} value={format(measures)} />
      ))}
    </dl>
  );
}
